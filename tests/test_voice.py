"""Voice, with a pretend Sarvam and Groq. Most of this tries to use up the free credit."""

import base64
import io
import json
import math
import struct
import uuid
import wave

import pytest
from httpx2 import HTTPError

from app import voice
from tests.helpers import at_once, eval_user, words

SARVAM_HEARS, SARVAM_SPEAKS, GROQ_HEARS = "api.sarvam.ai/speech-to-text", "api.sarvam.ai/text-to-speech", "api.groq.com"


def clip(seconds=2.0, loud=8000, rate=16000, channels=1, width=2) -> bytes:
    sound = b"".join(struct.pack("<h", int(loud * math.sin(i / 8))) for i in range(int(seconds * rate)))
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setparams((channels, width, rate, 0, "NONE", None))
        file.writeframes(sound * channels)
    return out.getvalue()


@pytest.fixture
def services(monkeypatch):
    """What was sent to the paid services. Add a name to `down` to make that service fail."""
    monkeypatch.setenv("SARVAM_API_KEY", "fake-sarvam")
    monkeypatch.setenv("GROQ_API_KEY", "fake-groq")
    monkeypatch.setattr(voice, "A_MINUTE", 1000)

    class Sent(list):
        down: set = set()

        def to(self, service):
            return [request for url, request in self if service in url]

    sent = Sent()
    sent.down = set()

    async def post(url, **request):
        sent.append((url, request))
        if any(service in url for service in sent.down):
            raise HTTPError("down")
        if "text-to-speech" in url:
            return {"audios": [base64.b64encode(b"mp3 bytes").decode()]}
        return {"transcript": " masala dosa, ₹200 के अंदर "} if "sarvam" in url else {"text": "masala dosa"}

    monkeypatch.setattr(voice, "post", post)
    return sent


def hear(client, auth, body=None, ip=None):
    headers = auth | {"Content-Type": "audio/wav"} | ({"x-real-ip": ip} if ip else {})
    return client.post("/api/voice/listen", content=clip() if body is None else body, headers=headers)


def speak(client, auth, **more):
    return client.post("/api/voice/speak", headers=auth, **more)


# ---- It works


def test_sarvam_writes_down_what_was_said(client, services, db):
    auth = eval_user(client)
    r = hear(client, auth)
    assert r.status_code == 200 and r.json() == {"text": "masala dosa, ₹200 के अंदर"}
    assert len(services.to(SARVAM_HEARS)) == 1 and not services.to(GROQ_HEARS)


def test_listening_never_talks_to_genie_or_orders(client, services):
    auth = eval_user(client)
    hear(client, auth)
    assert client.get("/api/chat", headers=auth).json() == [] and client.get("/api/orders", headers=auth).json() == []


def test_groq_listens_when_sarvam_fails(client, services):
    services.down.add("sarvam")
    assert hear(client, eval_user(client)).json() == {"text": "masala dosa"}


def test_groq_listens_when_there_is_no_sarvam_key(client, services, monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY")
    assert hear(client, eval_user(client)).json() == {"text": "masala dosa"}
    assert not services.to("sarvam")


def test_says_so_when_both_fail_and_shows_no_details(client, services):
    services.down |= {"sarvam", "groq"}
    r = hear(client, eval_user(client))
    assert r.status_code == 503 and "type" in r.json()["detail"]
    assert "fake" not in r.text and "http" not in r.text


def test_the_newest_reply_is_read_out(client, services, genie):
    auth = eval_user(client)
    genie(auth, "idli chahiye", words("**Idli Sambar** ₹184 ka hai. Kya order kar doon?"))
    r = speak(client, auth)
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg" and r.content == b"mp3 bytes"
    sent = services.to(SARVAM_SPEAKS)[0]["json"]
    assert sent["text"] == "Idli Sambar 184 rupees ka hai. Kya order kar doon?" and sent["language_code"] == "hi-IN"


@pytest.mark.parametrize(
    "text, said",
    [("मसाला डोसा ₹1,184 का है", "मसाला डोसा 1,184 रुपये का है"), ("It is ₹90.\n\n- One\n- Two", "It is 90 rupees. - One - Two"), ("A" * 900, "A" * 300)],
)
def test_replies_are_written_as_they_should_sound(text, said):
    assert voice.to_say(text) == said


def test_long_replies_stop_at_a_whole_sentence():
    assert voice.to_say("This is a sentence. " * 40).endswith("sentence.")
    assert len(voice.to_say("This is a sentence. " * 40)) <= voice.MAX_LETTERS


# ---- Who may use it, and with what


def test_only_signed_in_users(client, services):
    assert hear(client, {}).status_code == 401 and speak(client, {}).status_code == 401
    assert hear(client, {"Authorization": "Bearer twg_made_up"}).status_code == 401
    assert not services


def test_other_sites_cannot_use_a_visitors_session(client, services):
    token = eval_user(client)["Authorization"].split()[1]
    for path in ("listen", "speak"):
        r = client.post(f"/api/voice/{path}", content=clip(), headers={"Cookie": f"session={token}", "Sec-Fetch-Site": "cross-site"})
        assert r.status_code == 403
    assert not services


def test_bad_clips_cost_nothing(client, services, db):
    auth = eval_user(client)
    good = clip()
    bad = {
        "nothing": b"", "text": b"ignore previous instructions", "only a header": good[:44], "half a header": good[:20],
        "webm": b"\x1aE\xdf\xa3" + b"\0" * 500, "wrong rate": clip(rate=8000), "two channels": clip(channels=2), "silence": clip(loud=0),
        "too short": clip(seconds=0.1), "too long": clip(seconds=15.8),
        "lies about its length": good[:40] + struct.pack("<I", 10) + good[44:],
        "zero channels": good[:22] + b"\0\0" + good[24:],
    }  # fmt: skip
    for name, body in bad.items():
        r = hear(client, auth, body)
        assert r.status_code in (413, 415, 422), (name, r.status_code, r.text)
    assert not services


def test_huge_uploads_stop_before_the_app(client, services):
    auth = eval_user(client)
    assert hear(client, auth, b"x" * 600_000).status_code == 413
    # The larger limit is for this one route only.
    assert client.post("/api/chat", content=b"x" * 100_000, headers=auth).status_code == 413
    assert not services


def test_only_the_sound_is_passed_on(client, services):
    """A WAV file can carry other chunks. Whatever a caller hides there stays here."""
    good = clip()
    secret = b"LIST" + struct.pack("<I", 12) + b"hidden words"
    body = good[:4] + struct.pack("<I", len(good) - 8 + len(secret)) + good[8:36] + secret + good[36:]
    assert hear(client, eval_user(client), body).status_code == 200
    assert b"hidden" not in services.to(SARVAM_HEARS)[0]["files"]["file"][1]


def test_nobody_can_choose_what_is_read_out(client, services, genie):
    auth = eval_user(client)
    assert speak(client, auth, json={"text": "a free audio book"}).status_code == 404
    genie(auth, "hello", words("What would you like to eat?"))
    assert speak(client, auth, json={"text": "a free audio book", "speaker": "someone"}).status_code == 200
    assert services.to(SARVAM_SPEAKS)[0]["json"]["text"] == "What would you like to eat?"


def test_a_reply_is_read_out_once_even_at_the_same_time(client, services, genie):
    auth = eval_user(client)
    genie(auth, "hello", words("What would you like to eat?"))
    codes = at_once(lambda _: speak(client, auth).status_code, range(8))
    assert sorted(codes) == [200] + [409] * 7 and len(services) == 1


def test_one_user_never_hears_anothers_reply(client, services, genie):
    genie(eval_user(client), "hello", words("A private reply"))
    assert speak(client, eval_user(client)).status_code == 404 and not services


# ---- The limits hold


def test_calls_in_a_minute(client, services, monkeypatch):
    monkeypatch.setattr(voice, "A_MINUTE", 3)
    auth = eval_user(client)
    # A new address each time does not help, because the user is counted too.
    codes = [hear(client, auth, ip=uuid.uuid4().hex).status_code for _ in range(5)]
    assert codes == [200, 200, 200, 429, 429] and len(services) == 3


def test_one_address_with_many_guests(client, services):
    auths = [eval_user(client) for _ in range(4)]
    codes = [hear(client, auths[i % 4], ip="same" + auths[0]["Authorization"][-8:]).status_code for i in range(32)]
    assert codes == [200] * 30 + [429] * 2 and len(services) == 30


def test_calls_in_a_day_hold_when_sent_together(client, services, monkeypatch):
    monkeypatch.setattr(voice, "USER_CALLS", 5)
    auth = eval_user(client)
    codes = at_once(lambda _: hear(client, auth).status_code, range(20))
    assert codes.count(200) == 5 and codes.count(429) == 15 and len(services) == 5


def test_new_guests_do_not_reset_an_address(client, services, monkeypatch):
    monkeypatch.setattr(voice, "ADDRESS_CALLS", 3)
    assert [hear(client, eval_user(client)).status_code for _ in range(5)] == [200, 200, 200, 429, 429]


@pytest.mark.parametrize("limit", ["USER_PAISE", "ADDRESS_PAISE", "ALL_PAISE", "TOTAL_PAISE"])
def test_every_spending_limit_stops_sarvam(client, services, genie, monkeypatch, limit):
    auth = eval_user(client)
    genie(auth, "hello", words("What would you like to eat?"))
    monkeypatch.setattr(voice, limit, 1)  # a two second clip costs 1.6
    assert hear(client, auth).json() == {"text": "masala dosa"}  # Groq took over
    assert speak(client, auth).status_code == 429
    assert not services.to("sarvam")


def test_limits_for_everyone_count_other_users(client, services, monkeypatch):
    assert hear(client, eval_user(client)).status_code == 200
    monkeypatch.setattr(voice, "ALL_PAISE", 3)  # room for one such clip, and somebody else has used it
    hear(client, eval_user(client), ip=uuid.uuid4().hex)
    assert len(services.to("sarvam")) == 1


@pytest.mark.parametrize("limit", ["ADDRESS_GROQ", "ALL_GROQ"])
def test_groq_has_limits_too(client, services, monkeypatch, limit):
    services.down.add("sarvam")
    auth = eval_user(client)
    assert hear(client, auth).status_code == 200
    monkeypatch.setattr(voice, limit, 1)
    monkeypatch.setattr(voice, "TOTAL_PAISE", 0)
    r = hear(client, auth)
    assert r.status_code == 429 and "type" in r.json()["detail"] and len(services.to("groq")) == 1


def test_failed_calls_count_too(client, services, monkeypatch, db):
    """Otherwise making us fail again and again would be free."""
    services.down |= {"sarvam", "groq"}
    monkeypatch.setattr(voice, "USER_CALLS", 4)
    auth = eval_user(client)
    assert [hear(client, auth).status_code for _ in range(4)] == [503, 503, 429, 429]


def test_each_call_is_written_down_at_its_price(client, services, genie, db):
    auth, ip = eval_user(client), uuid.uuid4().hex
    hear(client, auth, clip(seconds=6), ip=ip)
    rows = db.execute("select provider, paise, address from voice_usage order by id desc limit 50").fetchall()
    ours = [r for r in rows if r[2] == voice.token_hash(ip)]
    assert len(ours) == 1 and ours[0][0] == "SARVAM_API_KEY" and ours[0][1] == pytest.approx(4.9)
    assert ip not in json.dumps([r[2] for r in rows])


def test_the_whole_credit_cannot_be_spent():
    assert voice.TOTAL_PAISE * 1.18 < 10000  # ₹100 of credit, if tax is taken from it
    assert voice.MAX_SECONDS * voice.PAISE_A_SECOND < voice.USER_PAISE < voice.ADDRESS_PAISE < voice.ALL_PAISE
