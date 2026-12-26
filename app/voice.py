"""Voice: Sarvam turns speech into text and Genie's replies into speech. Groq's Whisper listens when Sarvam cannot.

Sarvam is paid from a small free credit, so every call is written down before it is made, and refused over a limit."""

import base64
import io
import json
import logging
import os
import re
import wave
from array import array
from contextlib import suppress

from fastapi import APIRouter, HTTPException, Request, Response
from httpx2 import AsyncClient, HTTPError
from pydantic import BaseModel

from app.agent import language
from app.auth import CurrentUser, address, count_try, rate_limit, token_hash
from app.db import pool

log = logging.getLogger("voice")
router = APIRouter(prefix="/api/voice")

RATE, MAX_SECONDS, MAX_LETTERS = 16000, 15, 300
QUIET = 500  # the loudest sample of a clip with nothing in it, out of 32,768
A_MINUTE = 10  # calls by one user, listening and speaking together
# In a day
USER_CALLS, ADDRESS_CALLS = 60, 120
USER_PAISE, ADDRESS_PAISE, ALL_PAISE = 400, 800, 1500
ADDRESS_GROQ, ALL_GROQ = 30, 80  # Groq's own limit is 100
# Ever. The credit is ₹100, and prices do not include tax. Raise this after adding credit.
TOTAL_PAISE = 8000
# docs.sarvam.ai/api/getting-started/pricing, December 2026: ₹0.49 a minute to listen, ₹2 for 1,000 letters to speak
PAISE_A_SECOND, PAISE_A_LETTER = 49 / 60, 0.2

SARVAM, GROQ = "SARVAM_API_KEY", "GROQ_API_KEY"
FULL = "You have used your free voice for today. You can still type."


async def reserve(user_id: int, where: str, provider: str, paise: float, message_id: int | None = None) -> bool:
    """Write down one call before it is made. False if this provider has reached a limit."""
    async with pool.connection() as conn:
        # One at a time, or many requests at once would all see the same total and all pass.
        await conn.execute("select pg_advisory_xact_lock(hashtext('voice_usage'))")
        used = await conn.execute(
            """select coalesce(sum(paise), 0) as ever,
                   coalesce(sum(paise) filter (where today), 0) as everyone,
                   coalesce(sum(paise) filter (where today and mine), 0) as user_paise,
                   coalesce(sum(paise) filter (where today and here), 0) as address_paise,
                   count(*) filter (where today and mine) as user_calls,
                   count(*) filter (where today and here) as address_calls,
                   count(*) filter (where today and provider = 'GROQ_API_KEY') as groq,
                   count(*) filter (where today and here and provider = 'GROQ_API_KEY') as address_groq
               from (select *, created_at > now() - interval '1 day' as today, user_id = %s as mine, address = %s as here
                     from voice_usage) as v""",
            (user_id, where),
        )
        used = await used.fetchone()
        if used["user_calls"] >= USER_CALLS or used["address_calls"] >= ADDRESS_CALLS:
            raise HTTPException(429, FULL)
        if provider == GROQ and (used["groq"] >= ALL_GROQ or used["address_groq"] >= ADDRESS_GROQ):
            return False
        if provider == SARVAM and (
            used["ever"] + paise > TOTAL_PAISE
            or used["everyone"] + paise > ALL_PAISE
            or used["address_paise"] + paise > ADDRESS_PAISE
            or used["user_paise"] + paise > USER_PAISE
        ):
            return False
        done = await conn.execute(
            "insert into voice_usage (user_id, address, provider, paise, message_id) values (%s, %s, %s, %s, %s) "
            "on conflict (message_id) do nothing returning id",
            (user_id, where, provider, paise, message_id),
        )
        if not await done.fetchone():
            raise HTTPException(409, "That reply was already read out")
    return True


async def post(url: str, **request) -> dict:
    async with AsyncClient(timeout=10) as http:
        response = await http.post(url, **request)
        response.raise_for_status()
        return response.json()


# ---- Listening


def read_clip(body: bytes) -> tuple[bytes, float]:
    """The clip written again from its samples, and its length. So nothing else that was in the file is sent on."""
    try:
        with wave.open(io.BytesIO(body)) as file:
            if (file.getnchannels(), file.getsampwidth(), file.getframerate()) != (1, 2, RATE):
                raise wave.Error
            sound = file.readframes(file.getnframes())
    except (wave.Error, EOFError, ValueError):
        raise HTTPException(415, "Send a WAV file: 16-bit, one channel, 16,000 samples a second") from None
    samples = array("h", sound[: len(sound) // 2 * 2])
    seconds = len(samples) / RATE
    if seconds > MAX_SECONDS + 0.5:
        raise HTTPException(413, f"That is too long. Say it in {MAX_SECONDS} seconds.")
    if seconds < 0.3 or max(max(samples), -min(samples)) < QUIET:
        raise HTTPException(422, "I did not hear anything. Check your microphone and try again.")
    clean = io.BytesIO()
    with wave.open(clean, "wb") as file:
        file.setparams((1, 2, RATE, 0, "NONE", None))
        file.writeframes(samples.tobytes())
    return clean.getvalue(), seconds


async def ask_sarvam(clip: bytes) -> str:
    answer = await post(
        "https://api.sarvam.ai/speech-to-text",
        headers={"api-subscription-key": os.environ[SARVAM]},
        files={"file": ("clip.wav", clip, "audio/wav")},
        # codemix writes numbers as digits in Hindi, and keeps English words in English letters
        data={"model": "saaras:v4", "mode": "codemix", "keyterms": json.dumps(["Twiggy", "Genie", "masala dosa", "biryani"])},
    )
    return answer["transcript"]


async def ask_groq(clip: bytes) -> str:
    answer = await post(
        "https://api.groq.com/openai/v1/audio/transcriptions",
        headers={"Authorization": f"Bearer {os.environ[GROQ]}"},
        files={"file": ("clip.wav", clip, "audio/wav")},
        data={"model": "whisper-large-v3-turbo", "temperature": "0"},
    )
    return answer["text"]


class Heard(BaseModel):
    text: str


@router.post("/listen", dependencies=[rate_limit("voice", 30)])
async def listen(request: Request, user: CurrentUser) -> Heard:
    """What was said in a short WAV clip. It is not sent to Genie: the user reads it first. The sound is not kept."""
    await count_try(f"voice:{user['id']}", A_MINUTE)
    clip, seconds = read_clip(await request.body())
    where, tried = token_hash(address(request)), False
    for key, ask, paise in ((SARVAM, ask_sarvam, seconds * PAISE_A_SECOND), (GROQ, ask_groq, 0)):
        if not os.environ.get(key) or not await reserve(user["id"], where, key, paise):
            continue
        tried = True
        try:
            text = (await ask(clip)).replace("\x00", "").strip()[:500]
        except (HTTPError, KeyError, ValueError, AttributeError) as error:
            log.warning("%s could not listen: %s", key, type(error).__name__)
            continue
        if not text:
            raise HTTPException(422, "I could not make out any words. Try again, a little closer to the microphone.")
        return Heard(text=text)
    if tried:
        raise HTTPException(503, "I cannot listen right now. You can still type.")
    raise HTTPException(429, "Voice has reached its free limit for today. You can still type.")


# ---- Speaking


def to_say(text: str) -> str:
    """A reply as it should sound: no markup, amounts in words that can be said, and whole sentences up to the limit."""
    word = "रुपये" if re.search(r"[\u0900-\u097f]", text) else "rupees"
    text = re.sub(r"₹\s?(\d[\d,]*)", rf"\1 {word}", text)
    text = " ".join(re.sub(r"[*_#`>|]", " ", text).split())
    if len(text) > MAX_LETTERS:
        text = text[:MAX_LETTERS]
        text = text[: max(text.rfind(end) for end in ".?!।") + 1] or text
    return text


@router.post("/speak", dependencies=[rate_limit("voice", 30)])
async def speak(request: Request, user: CurrentUser) -> Response:
    """Genie's newest reply as an MP3, once. It takes no text, so nobody can use it to read out something else."""
    await count_try(f"voice:{user['id']}", A_MINUTE)
    async with pool.connection() as conn:
        reply = await conn.execute(
            "select id, message->>'content' as text from messages where user_id = %s and in_chat "
            "and message->>'role' = 'assistant' and message->>'content' <> '' order by id desc limit 1",
            (user["id"],),
        )
        reply = await reply.fetchone()
    text = to_say(reply["text"]) if reply else ""
    if not text:
        raise HTTPException(404, "There is no reply to read out")
    where = token_hash(address(request))
    if not os.environ.get(SARVAM) or not await reserve(user["id"], where, SARVAM, len(text) * PAISE_A_LETTER, reply["id"]):
        raise HTTPException(429, "Spoken replies have reached their free limit for today")
    with suppress(HTTPError, KeyError, ValueError, IndexError, TypeError):
        answer = await post(
            "https://api.sarvam.ai/text-to-speech",
            headers={"api-subscription-key": os.environ[SARVAM]},
            json={
                "text": text,
                "language_code": "en-IN" if language([text]) == "English" else "hi-IN",
                "model": "bulbul:v4-flash",
                "speaker": "simran_en_customer",
                "output_audio_codec": "mp3",
            },
        )
        return Response(base64.b64decode(answer["audios"][0]), media_type="audio/mpeg")
    log.warning("Sarvam could not speak")
    raise HTTPException(503, "I cannot speak right now")
