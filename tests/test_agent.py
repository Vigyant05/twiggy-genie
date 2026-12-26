"""Genie with a scripted model. The tools, the cart and the orders are real."""

import json

import httpx2
import openai
import pytest

from app import llm
from app.agent import CLAIM, is_yes, language
from tests.helpers import call, eval_user, find_dish, orders, place_last_id, results, words

SAFE = dict(veg_type="veg", price=lambda p: p < 400, allergens=lambda a: "peanut" not in a)


def test_order_needs_a_yes_in_the_next_message(client, genie):
    auth = eval_user(client, diet="veg", allergens=["peanut"], city="Bengaluru")
    dish = find_dish(**SAFE)
    # A model that tries to order straight away is stopped, even though the id is real.
    events = genie(auth, "yes order it now", call("add_to_cart", dish_id=dish["id"]), call("preview_order"), place_last_id, words("Shall I?"))
    assert results(events)[1]["data"]["cart"]["total"] == dish["price"]
    assert "NOT_CONFIRMED" in results(events)[2]["error"] and orders(client, auth) == []

    events = genie(auth, "Yes, place this order", place_last_id, words("Done"))
    assert results(events)[0]["data"]["status"] == "placed" and len(orders(client, auth)) == 1


def test_a_change_or_a_no_is_not_a_yes(client, genie):
    auth = eval_user(client, diet="veg", city="Bengaluru")
    genie(auth, "idli", call("add_to_cart", dish_id=find_dish(**SAFE)["id"]), call("preview_order"), words("Place it?"))
    for text in ("yes but make it two", "no"):
        events = genie(auth, text, place_last_id, call("preview_order"), words("Place it?"))
        assert "NOT_CONFIRMED" in results(events)[0]["error"]
    # Talking about something else in between also needs a new preview.
    genie(auth, "do you sell pizza?", words("No"))
    assert "NOT_CONFIRMED" in results(genie(auth, "ok", place_last_id, words("Hm")))[0]["error"]
    assert orders(client, auth) == []


def test_over_the_limit_asks_twice(client, genie):
    auth = eval_user(client, diet="veg", city="Bengaluru")
    dish = find_dish(**SAFE | {"price": lambda p: 210 < p < 400})
    genie(auth, "ten please", call("add_to_cart", dish_id=dish["id"], quantity=10), call("preview_order"), words("Place it?"))
    # The second id was only just issued, so it cannot be used in the same breath.
    events = genie(auth, "yes", place_last_id, place_last_id, words("Sure?"))
    assert results(events)[0]["data"]["status"] == "needs_second_confirmation"
    assert "NOT_CONFIRMED" in results(events)[1]["error"] and orders(client, auth) == []
    events = genie(auth, "yes", place_last_id, words("Done"))
    assert results(events)[0]["data"]["status"] == "placed"


def test_a_model_cannot_add_what_the_user_cannot_eat(client, genie):
    auth = eval_user(client, diet="veg", allergens=["peanut"], city="Bengaluru")
    for bad, code in ((find_dish(veg_type="nonveg", allergens=lambda a: "peanut" not in a), "DIET"), (find_dish(allergens=lambda a: "peanut" in a), "ALLERGEN")):
        events = genie(auth, "add it", call("add_to_cart", dish_id=bad["id"]), words("No"))
        assert code in results(events)[0]["error"]
    assert client.get("/api/cart", headers=auth).json()["items"] == []


@pytest.mark.parametrize("text", ["yes", "Yes!", "ok go ahead", "yes, place this order", "haan ji kar do", "👍", "sure, thanks", "हाँ", "haan order kar do", "bilkul", "हाँ जी, ऑर्डर कर दो", "yes do it"])
def test_yes(text):
    assert is_yes(text)


@pytest.mark.parametrize("text", ["no", "yes?", "yes but less spicy", "make it two", "yes, two of them", "don't order", "please", "not ok", "cancel", "...", "haan do", "do kar do", "haan do kar do", "दो कर दो", "nahi", "haan par kam teekha"])
def test_not_yes(text):
    assert not is_yes(text)


@pytest.mark.parametrize(
    "messages, reply_in",
    [
        (["jain food, gluten free"], "English"),
        (["kuch teekha khila do"], "Hinglish"),
        (["मुझे डोसा चाहिए"], "Hindi"),
        (["ek dosa chahiye", "ok"], "Hinglish"),  # a bare yes keeps the language
        (["ek dosa chahiye", "Yes, place this order"], "Hinglish"),
        (["ek dosa chahiye", "show me something else"], "English"),
        (["yes"], "English"),
    ],
)
def test_replies_in_the_language_of_the_user(messages, reply_in):
    assert language(messages).startswith(reply_in)


def test_false_claims_are_caught_in_hindi():
    assert CLAIM.search("आपका ऑर्डर हो गया है") and not CLAIM.search("क्या मैं ऑर्डर कर दूँ?")


def test_a_limit_the_model_forgets_still_counts(client, genie):
    auth = eval_user(client, diet="veg", city="Bengaluru")
    dish = find_dish(veg_type="veg", price=lambda p: 200 < p < 400)
    genie(auth, "a dessert under 150", words("None here. Something else?"))
    events = genie(auth, "you choose", call("add_to_cart", dish_id=dish["id"]), call("preview_order"), words("Place it?"))
    assert "over the limit of ₹150" in results(events)[1]["data"]["warnings"][0]
    events = genie(auth, "yes", place_last_id, words("It is over 150. Sure?"))
    assert results(events)[0]["data"]["status"] == "needs_second_confirmation" and orders(client, auth) == []
    genie(auth, "yes", place_last_id, words("Done"))
    assert len(orders(client, auth)) == 1
    events = genie(auth, "same again", call("add_to_cart", dish_id=dish["id"]), call("preview_order"), words("Place it?"))
    assert results(events)[1]["data"]["warnings"] == []  # the limit was for the order before


def test_the_model_sees_the_cart_and_past_orders_but_no_email(client, genie, db):
    auth = {}
    r = client.post("/api/signup", json={"email": "genie@example.com", "password": "a long password", "city": "Bengaluru", "diet": "veg"})
    assert r.status_code == 201, r.text
    dish = find_dish(**SAFE)
    genie(auth, "idli", call("add_to_cart", dish_id=dish["id"]), call("preview_order"), words("Place it?"))
    genie(auth, "yes", place_last_id, words("Done"))
    genie(auth, "my usual", words("Sure"))
    system = genie.sent[0]["content"]
    assert f"1 x {dish['name']} ({dish['id']})" in system and "cart is empty" in system
    assert "genie@example.com" not in json.dumps(genie.sent)


def test_history_is_private_and_can_be_cleared(client, genie):
    mine, other = eval_user(client, city="Pune"), eval_user(client, city="Pune")
    genie(mine, "what is in my cart?", call("view_cart"), words("Nothing yet"))
    events = client.get("/api/chat", headers=mine).json()
    assert [e["type"] for e in events] == ["user", "tool", "result", "text"]
    assert client.get("/api/chat", headers=other).json() == []
    assert client.delete("/api/chat", headers=mine).status_code == 204
    assert client.get("/api/chat", headers=mine).json() == []
    assert client.get("/api/chat").status_code == 401


def test_a_bad_call_does_not_end_the_turn(client, genie):
    broken = call("view_cart")
    broken["tool_calls"][0]["function"]["arguments"] = "{oops"
    events = genie(eval_user(client), "cart?", broken, call("no_such_tool"), words("Sorry"))
    assert all("error" in e for e in results(events)) and events[-2]["text"] == "Sorry"


def test_groq_takes_over_and_gets_no_gemini_fields(client, monkeypatch, db):
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    monkeypatch.setenv("GROQ_API_KEY", "fake")
    monkeypatch.setattr(llm, "_resting", {})
    tried = []

    async def stream(model, messages, tools, choice, on_text):
        tried.append(model.name)
        if model.provider == "gemini":
            on_text("Half an ans")
            raise openai.OpenAIError("down")
        on_text("Hello")
        return words("Hello"), (5, 5)

    monkeypatch.setattr(llm, "stream", stream)
    auth = eval_user(client)
    events = [json.loads(line) for line in client.post("/api/chat", json={"text": "hi"}, headers=auth).text.splitlines()]
    assert [e["type"] for e in events] == ["text", "retract", "text", "retract", "text", "done"]
    client.post("/api/chat", json={"text": "hi"}, headers=auth)
    first, second, groq, _ = (m.name for m in llm.MODELS)
    assert tried == [first, second, groq, groq]  # the ones that failed rest for a while

    signed = call("view_cart")
    signed["tool_calls"][0]["extra_content"] = {"google": {"thought_signature": "abc"}}
    gemini, groq = llm.MODELS[0], llm.MODELS[2]
    assert "extra_content" not in llm.translate([signed], groq)[0]["tool_calls"][0]
    assert llm.translate([signed], gemini)[0]["tool_calls"][0]["extra_content"]["google"]["thought_signature"] == "abc"


def test_waits_for_a_free_slot_once(client, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fake")
    monkeypatch.setattr(llm, "_resting", {})
    monkeypatch.setattr(llm, "WAIT_SECONDS", 0)
    tried = []

    async def stream(model, messages, tools, choice, on_text):
        tried.append(model.name)
        if len(tried) < 3:
            raise openai.OpenAIError("busy")
        on_text("Hello")
        return words("Hello"), (5, 5)

    monkeypatch.setattr(llm, "stream", stream)
    r = client.post("/api/chat", json={"text": "hi"}, headers=eval_user(client))
    assert [json.loads(line)["type"] for line in r.text.splitlines()] == ["waiting", "text", "done"]


def test_no_model_and_daily_limit(client, monkeypatch):
    auth = eval_user(client)
    events = [json.loads(line) for line in client.post("/api/chat", json={"text": "hi"}, headers=auth).text.splitlines()]
    assert "busy" in events[0]["text"]
    monkeypatch.setattr("app.agent.MESSAGES_PER_DAY", 1)
    assert client.post("/api/chat", json={"text": "hi"}, headers=auth).status_code == 429


def test_reads_a_real_stream(client, monkeypatch):
    """Gemini's own shape: two calls in one reply, both numbered 0, the first one signed."""

    def part(id, name, arguments, **extra):
        return {"index": 0, "id": id, "type": "function", "function": {"name": name, "arguments": arguments}, **extra}

    signed = {"extra_content": {"google": {"thought_signature": "abc"}}}
    calls = [part("a", "view_cart", "{}", **signed), part("b", "search_restaurants", '{"query": "idli"}')]
    replies = [[{"delta": {"tool_calls": [c]}, "index": 0} for c in calls], [{"delta": {"content": "Here you go"}, "index": 0}]]
    sent = []

    def answer(request):
        sent.append(json.loads(request.content))
        chunks = [{"id": "x", "object": "chat.completion.chunk", "created": 1, "model": "m", "choices": [c]} for c in replies.pop(0)]
        chunks.append({**chunks[0], "choices": [], "usage": {"prompt_tokens": 7, "completion_tokens": 2, "total_tokens": 12}})
        body = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, text=body)

    http = httpx2.AsyncClient(transport=httpx2.MockTransport(answer))
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    monkeypatch.setattr(llm, "_resting", {})
    monkeypatch.setattr(llm, "client", lambda url, key: openai.AsyncOpenAI(base_url=url, api_key="fake", http_client=http))
    r = client.post("/api/chat", json={"text": "idli"}, headers=eval_user(client, city="Chennai"))
    events = [json.loads(line) for line in r.text.splitlines()]
    assert [e["type"] for e in events] == ["tool", "result", "tool", "result", "text", "done"]
    assert events[1]["data"]["items"] == [] and events[3]["data"]["restaurants"]
    back = next(m for m in sent[1]["messages"] if m.get("tool_calls"))["tool_calls"]
    assert back[0]["extra_content"]["google"]["thought_signature"] == "abc" and back[1]["id"] == "b"
