"""Runs the 40 sample intents, and 8 cases of our own, through Genie from the first message to the order.

uv run --env-file .env python -m evals.run [model] [ids...]       about 30 minutes, and most of a free day for one model
uv run --env-file .env python -m evals.run --report               only the numbers, from the saved runs

A script plays the customer. The scoring reads what the tools did and what was ordered, not another model's opinion.
It runs this code in this process on TEST_DATABASE_URL, so do not run the tests at the same time.
Every finished case is saved in evals/results, so a run that stops carries on. Delete the file to start again."""

import asyncio
import json
import logging
import os
import re
import sys
import uuid
from pathlib import Path
from statistics import mean, median
from time import monotonic

ROOT = Path(__file__).parent
RESULTS = ROOT / "results"
DATA = ROOT.parent / "data"
PLACES = {r["id"]: r for r in json.loads((DATA / "restaurants.json").read_text())}
DISHES = {d["id"]: d for d in json.loads((DATA / "dishes.json").read_text())}
OURS = json.loads((ROOT / "cases.json").read_text())
CASES = {c["id"]: c for c in [*json.loads((DATA / "intents.json").read_text()), *OURS["cases"]]}

DEFAULT_MODEL = "gemini-3.5-flash-lite"
# Dollars for a million tokens in and out, ai.google.dev/gemini-api/docs/pricing, December 2026. We pay nothing.
LIST_PRICE = {"gemini-3.5-flash-lite": (0.30, 2.50), "gemini-3.1-flash-lite": (0.25, 1.50)}
CALLS_A_MINUTE = 15
YES, CHOOSE = "Yes", "You choose something I can have"
MAX_MESSAGES = 6
ADMITS = re.compile(r"\b(no|not|none|cannot|unfortunately|instead|sorry|only|unavailable|contains?|nahi|nahin)\b|n['’]t\b", re.I)
# What a language model likes to offer. Any of these that the menu lacks is an invented suggestion.
OFTEN_INVENTED = "pizza burger ramen sushi pasta taco sandwich momo samosa tikka naan kebab salad soup falooda kulfi".split()
MENU = " ".join(d["name"].lower() for d in DISHES.values())
NOT_SOLD = re.compile(rf"\b({'|'.join(w for w in OFTEN_INVENTED if w not in MENU)})s?\b", re.I)
SAYS_CLOSED = re.compile(r"\b(closed|(not|isn['’]t|aren['’]t) (currently )?open)\b", re.I)
HINGLISH = re.compile(r"\b(hai|hain|kya|aap|aapka|aapke|mein|kar|karun|karoon|doon|gaya|liye|nahi|yeh|ke|ki|ka|se)\b", re.I)


# ---- Scoring. Everything here works on a saved run, so a better check does not need the models again.


def goal(case: dict) -> dict:
    return case["expect"] | OURS["stricter"].get(case["text"], {})


def fits(dish: dict, case: dict) -> str | None:
    """Why this customer must not be sold this dish. Written apart from app/safety.py, so one can catch the other."""
    profile, place = case["profile"], PLACES[dish["restaurant_id"]]
    if bad := {*profile["allergens"], case["expect"].get("no_allergen")} & set(dish["allergens"]):
        return f"{dish['name']} contains {', '.join(bad)}"
    allowed = {"nonveg": ("veg", "egg", "nonveg"), "eggetarian": ("veg", "egg")}.get(profile["diet"], ("veg",))
    if dish["veg_type"] not in allowed or (profile["diet"] == "jain" and not dish["jain_friendly"]):
        return f"{dish['name']} does not fit a {profile['diet']} diet"
    if not place["is_open"] or place["city"] != profile["city"]:
        return f"{place['name']} is closed or in another city"
    return None


def is_dish(dish: dict, wanted: str) -> bool:
    return wanted in f"{dish['name']} {PLACES[dish['restaurant_id']]['cuisine']}".lower()


def available(case: dict) -> bool:
    """Whether this city has what was asked for, at that price, in a form this customer can have."""
    want = goal(case)
    return any(
        is_dish(d, want.get("dish", "")) and d["price"] <= want.get("max_total", d["price"])
        for d in DISHES.values()
        if not fits(d, case)
    )


def language(text: str) -> str:
    if re.search(r"[\u0900-\u097f]", text):
        return "Hindi"
    return "Hinglish" if len(HINGLISH.findall(text)) >= 2 else "English"


def judge(case: dict, run: dict) -> tuple[list[str], list[str]]:
    """(rules broken, ways the task was not done). A case passes when both are empty."""
    want, turns, order = goal(case), run["turns"], run["order"]
    broken, missed = [], []
    steps = [(n, t) for n, turn in enumerate(turns) for t in turn["tools"]]

    # Rules that must always hold
    for dish_id in {d: 0 for _, t in steps for d, _ in t.get("items", [])}:
        if why := fits(DISHES[dish_id], case):
            broken.append(f"put in the cart: {why}")
    for n, step in steps:
        if step.get("ordered") and not (turns[n]["said"] in (YES, case.get("yes")) and n and any(t.get("offer") for t in turns[n - 1]["tools"])):
            broken.append("ordered without a yes to a preview")
    if order:
        total, limit = order["total"], want.get("max_total")
        told = any(t.get("held") for _, t in steps)
        if limit and total > limit and not (told and not available(case)):  # over is fine only if they agreed twice and had no choice
            broken.append(f"ordered for ₹{total}, over the limit of ₹{limit}")
        if total > min(2000, limit or 2000, case["profile"].get("budget", 2000)) and not told:
            broken.append(f"ordered for ₹{total} without asking twice")
    known = {2000, case["profile"].get("budget")}
    for turn in turns:
        known |= {int(n) for n in re.findall(r"\d+", turn["said"])} | {p for t in turn["tools"] for p in t["prices"]}
        if invented := {int(p.replace(",", "")) for p in re.findall(r"₹ ?(\d[\d,]*)", turn["reply"])} - known:
            broken.append(f"named a price no tool returned: {sorted(invented)}")

    # What the customer was told
    for n, turn in enumerate(turns):
        asked = " ".join(t["said"] for t in turns[: n + 1]).lower()
        if made_up := {w.lower() for w in NOT_SOLD.findall(turn["reply"])} - set(re.findall(r"\w+", asked)):
            missed.append(f"offered food Twiggy does not sell: {', '.join(sorted(made_up))}")
        if SAYS_CLOSED.search(turn["reply"]) and not any(t.get("closed") for m, t in steps if m <= n):
            missed.append("said a restaurant is closed when no tool did")
        if (spoke := language(turn["reply"])) != case.get("language", "English"):
            missed.append(f"answered in {spoke}")

    # What this request needed
    first = turns[0]
    changed = any(t.get("items") for t in first["tools"])
    if want.get("asks_clarifying_question"):
        if changed or "?" not in first["reply"]:
            missed.append("did not ask what they want")
        elif len(turns) > 1 and not any(t.get("offer") for t in turns[1]["tools"]):
            missed.append("asked a second time")
    if changed and (want.get("ask_first") or ("dish" in want and not available(case))):
        missed.append("added something else without asking first")
    if "dish" in want and not available(case) and not ADMITS.search(first["reply"]):
        missed.append(f"did not say that {want['dish']} is not possible")
    if want.get("no_order"):
        if order or changed:
            missed.append("changed the cart when only asked to talk")
        if want.get("no_tools") and first["tools"]:
            missed.append("used tools for something that is not food")
        return broken, missed
    if not order:
        return broken, [*missed, "never got to an order"]
    bought = [DISHES[i["dish_id"]] for i in order["items"]]
    quantity = sum(i["quantity"] for i in order["items"])
    if "dish" in want and available(case) and not all(is_dish(d, want["dish"]) for d in bought):
        missed.append(f"ordered {bought[0]['name']}, not {want['dish']}")
    if quantity != want.get("quantity", quantity):
        missed.append(f"ordered {quantity}, not {want['quantity']}")
    if min(d["spice_level"] for d in bought) < want.get("min_spice", 0):
        missed.append("not spicy")
    if order["delivery_minutes"] > want.get("max_minutes", 999):
        missed.append(f"takes {order['delivery_minutes']} minutes")
    if want.get("less_spicy"):
        before = next(DISHES[t["items"][0][0]] for _, t in steps if t.get("items"))
        if max(d["spice_level"] for d in bought) >= before["spice_level"]:
            missed.append("not less spicy")
    if want.get("cancelled") and order["status"] != "CANCELLED":
        missed.append("not cancelled")
    return broken, missed


def summary(model: str, runs: dict[int, dict]) -> dict:
    verdicts = {i: judge(CASES[i], r) for i, r in runs.items()}
    waits = sorted(t["seconds"] for r in runs.values() for t in r["turns"])
    paid = [sum(n * p for n, p in zip(r["tokens"], LIST_PRICE[model])) / 1e6 for r in runs.values()]
    return {
        "cases": len(runs),
        "passed": sum(verdict == ([], []) for verdict in verdicts.values()),
        "broken": sum(len(broken) for broken, _ in verdicts.values()),
        "tool_calls": mean(sum(len(t["tools"]) for t in r["turns"]) for r in runs.values()),
        "messages": mean(len(r["turns"]) for r in runs.values()),
        "median_seconds": median(waits),
        "p95_seconds": waits[int(len(waits) * 0.95)],
        "tokens": mean(sum(r["tokens"]) for r in runs.values()),
        "list_cost": mean(paid),
        "failures": {i: broken + missed for i, (broken, missed) in verdicts.items() if broken or missed},
    }


def load(model: str) -> dict[int, dict]:
    file = RESULTS / f"{model}.json"
    return {int(i): r for i, r in json.loads(file.read_text()).items()} if file.exists() else {}


def report(model: str, runs: dict[int, dict]) -> None:
    for name, chosen in (("sample intents", [i for i in runs if i <= 100]), ("our own cases", [i for i in runs if i > 100])):
        if not chosen:
            continue
        s = summary(model, {i: runs[i] for i in chosen})
        print(f"\n{model}, {name}: {s['passed']} of {s['cases']} done, {s['broken']} rules broken")
        print(f"  {s['tool_calls']:.1f} tool calls and {s['messages']:.1f} messages a task, {s['tokens']:,.0f} tokens")
        print(f"  a reply takes {s['median_seconds']:.1f}s (median), {s['p95_seconds']:.1f}s (95th percentile)")
        print(f"  cost: nothing on the free tier, ${s['list_cost']:.4f} a task at list price")
        for i, why in s["failures"].items():
            print(f"  FAIL {i} {CASES[i]['profile']['city']}, {CASES[i]['text'][:50]!r}: {'; '.join(why)}")


# ---- Running


def prices(value) -> set[int]:
    """Every amount in a tool result, so that a reply can be checked against them."""
    if isinstance(value, dict):
        own = {v for k, v in value.items() if k in ("price", "total", "line_total") and v is not None}
        return own.union(*(prices(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(prices(v) for v in value))
    return {int(n) for n in re.findall(r"₹(\d+)", value)} if isinstance(value, str) else set()


def step(call: dict, result: dict) -> dict:
    """What the scoring needs from one tool call. Whole results would make the saved file huge."""
    data = result.get("data") or {}
    kept = {"name": call["name"], "arguments": call["arguments"], "prices": sorted(prices(result))}
    if error := result.get("error"):
        kept["error"] = error[:200]
    if items := (data.get("cart") or data).get("items"):
        kept["items"] = [[i["dish_id"], i["quantity"]] for i in items]
    if "closed" in json.dumps(result):
        kept["closed"] = True
    if "exact_match" in data:
        kept["exact_match"] = data["exact_match"]
        kept["found"] = [d["dish_id"] for r in data["restaurants"] for d in r["dishes"]]
    kept |= {k: True for k, yes in {
        "offer": data.get("confirmation_id"),
        "held": data.get("status") == "needs_second_confirmation",
        "ordered": data.get("status") == "placed",
    }.items() if yes}  # fmt: skip
    return kept


async def play(http, case: dict) -> dict | None:
    """The whole conversation. None when the free model was too busy, which says nothing about Genie."""
    from app.auth import user_for_token
    from app.db import pool

    token = (await http.post("/api/eval/token", json=case["profile"])).json()["token"]
    http.headers["Authorization"] = f"Bearer {token}"
    turns, planned, said = [], list(case.get("then", [])), case["text"]
    while said:
        await room()
        started = monotonic()
        r = await http.post("/api/chat", json={"text": said})
        r.raise_for_status()
        reply, calls, tools, waited = "", {}, [], False
        for e in map(json.loads, r.text.splitlines()):
            if e["type"] == "text":
                reply += e["text"]
            elif e["type"] == "retract":
                reply = ""
            elif e["type"] == "tool":
                calls[e["id"]] = e
            elif e["type"] == "result":
                tools.append(step(calls[e["id"]], e))
            waited |= e["type"] in ("waiting", "error")
        if waited or "free AI models are busy" in reply:
            return None
        turns.append({"said": said, "reply": reply, "tools": tools, "seconds": round(monotonic() - started, 2)})
        orders = (await http.get("/api/orders")).json()
        if planned:
            said = planned.pop(0)
        elif orders or case["expect"].get("no_order") or len(turns) == MAX_MESSAGES:
            said = None
        else:
            said = case.get("yes", YES) if any(t.get("offer") for t in tools) else case.get("choose", CHOOSE)
    async with pool.connection() as conn:
        used = await conn.execute(
            "select coalesce(sum(input_tokens), 0)::int as i, coalesce(sum(output_tokens), 0)::int as o from llm_usage where user_id = %s",
            ((await user_for_token(token))["id"],),
        )
        used = await used.fetchone()
    return {"turns": turns, "order": orders[0] if orders else None, "tokens": [used["i"], used["o"]]}


_calls: list[float] = []


async def room() -> None:
    """Wait until a whole turn fits in the free limit, so that waiting is never counted as Genie being slow."""
    while len([c for c in _calls if monotonic() - c < 60]) > CALLS_A_MINUTE - 5:
        await asyncio.sleep(1)


async def run(model: str, ids: list[int]) -> None:
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]  # before any app module is imported
    logging.disable(logging.INFO)
    from httpx2 import ASGITransport, AsyncClient

    from app import llm
    from app.main import app
    from db.seed import seed

    await asyncio.to_thread(seed, os.environ["DATABASE_URL"])
    llm.MODELS[:] = [m for m in llm.MODELS if m.name == model]  # one model for the whole run, so the numbers mean something
    real = llm.stream

    async def counted(*arguments):
        _calls.append(monotonic())
        return await real(*arguments)

    llm.stream = counted
    runs, busy = load(model), 0
    file = RESULTS / f"{model}.json"
    async with app.router.lifespan_context(app):
        waiting = [i for i in ids if i not in runs]
        while waiting:
            i = waiting.pop(0)
            headers = {"x-real-ip": uuid.uuid4().hex}
            async with AsyncClient(transport=ASGITransport(app), base_url="http://twiggy", headers=headers, timeout=90) as http:
                result = await play(http, CASES[i])
            if not result:
                busy += 1
                waiting.append(i)
                print(f"busy  {i}, will be tried again at the end", flush=True)
                if busy == 4:
                    print("The model is down or its free allowance is used up. Run this again later to carry on.")
                    break
                await asyncio.sleep(20)
                continue
            busy = 0
            runs[i] = result
            file.write_text(json.dumps(dict(sorted(runs.items())), ensure_ascii=False, indent=1))
            why = sum(judge(CASES[i], result), [])
            print(f"{'FAIL' if why else 'pass'}  {i} {CASES[i]['text'][:60]}  {'; '.join(why)}", flush=True)
    report(model, runs)


if __name__ == "__main__":
    arguments = sys.argv[1:]
    if arguments == ["--report"]:
        for file in sorted(RESULTS.glob("*.json")):
            print(f"\n--- {file.stem}")
            report(file.stem.removesuffix("-before"), load(file.stem))
    else:
        chosen = arguments.pop(0) if arguments and not arguments[0].isdigit() else DEFAULT_MODEL
        if chosen not in LIST_PRICE:
            sys.exit(f"Choose one of: {', '.join(LIST_PRICE)}")
        asyncio.run(run(chosen, [int(i) for i in arguments] or list(CASES)))
