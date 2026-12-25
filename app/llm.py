"""Calls the free models: Gemini first, Groq when Gemini is busy or down."""

import asyncio
import logging
import os
from collections.abc import Callable
from functools import cache
from time import monotonic
from typing import NamedTuple

from openai import AsyncOpenAI, OpenAIError

from app.db import pool

log = logging.getLogger("genie")
REST_SECONDS = 30
WAIT_SECONDS = 12


class Model(NamedTuple):
    name: str
    provider: str
    url: str
    key: str
    options: dict


GEMINI = ("gemini", "https://generativelanguage.googleapis.com/v1beta/openai/", "GEMINI_API_KEY")
GROQ = ("groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY")
# Each model has its own free allowance: 15 calls a minute on Gemini, 8,000 tokens a minute on Groq.
MODELS = [
    Model("gemini-3.5-flash-lite", *GEMINI, {}),
    Model("gemini-3.1-flash-lite", *GEMINI, {}),
    Model("openai/gpt-oss-120b", *GROQ, {"reasoning_effort": "low"}),
    Model("openai/gpt-oss-20b", *GROQ, {"reasoning_effort": "low"}),
]
_resting: dict[str, float] = {}  # models that just failed, and until when to try them last


class Unavailable(Exception):
    """No model could answer."""


@cache
def client(url: str, key: str) -> AsyncOpenAI:
    # The timeout is the longest silence allowed, not the length of the whole answer.
    return AsyncOpenAI(base_url=url, api_key=os.environ[key], max_retries=0, timeout=12)


def translate(messages: list[dict], model: Model) -> list[dict]:
    """Gemini signs its tool calls and wants the signature back. Groq rejects the extra field."""
    out = []
    for message in messages:
        if calls := message.get("tool_calls"):
            calls = [{k: v for k, v in call.items() if k != "extra_content"} | signature(call, model) for call in calls]
            message = message | {"tool_calls": calls}
        out.append(message)
    return out


def signature(call: dict, model: Model) -> dict:
    if model.provider != "gemini":
        return {}
    # Google's documented value for a call that another model made.
    other = {"google": {"thought_signature": "skip_thought_signature_validator"}}
    return {"extra_content": call.get("extra_content") or other}


async def stream(model: Model, messages: list[dict], tools: list[dict], choice: str, on_text: Callable):
    """One call to one model. Returns its message and the tokens used."""
    text, calls, usage = "", [], None
    async for chunk in await client(model.url, model.key).chat.completions.create(
        model=model.name,
        messages=translate(messages, model),
        tools=tools,
        tool_choice=choice,
        max_tokens=1500,
        stream=True,
        stream_options={"include_usage": True},
        **model.options,
    ):
        usage = chunk.usage or usage
        for delta in (c.delta for c in chunk.choices):
            if delta.content:
                text += delta.content
                on_text(delta.content)
            for part in delta.tool_calls or []:
                # A new id starts a new call. Gemini numbers parallel calls all 0, so the index cannot tell.
                if part.id and (not calls or calls[-1]["id"] != part.id):
                    calls.append({"id": part.id, "type": "function", "function": {"name": "", "arguments": ""}})
                    if extra := (part.model_extra or {}).get("extra_content"):
                        calls[-1]["extra_content"] = extra
                calls[-1]["function"]["name"] += part.function.name or ""
                calls[-1]["function"]["arguments"] += part.function.arguments or ""
    message = {"role": "assistant", "content": text}
    if calls:
        message["tool_calls"] = calls
    return message, (usage.prompt_tokens, usage.total_tokens - usage.prompt_tokens) if usage else (0, 0)


async def complete(user_id: int, messages: list[dict], tools: list[dict], choice: str, emit: Callable) -> dict:
    """The next message from the first model that answers. Every call is recorded."""
    ready = [m for m in MODELS if os.environ.get(m.key)]
    for attempt in range(2 if ready else 0):
        if attempt:
            # The free limits are per minute, so a short wait usually frees one up.
            emit("waiting")
            await asyncio.sleep(WAIT_SECONDS)
        for model in sorted(ready, key=lambda m: _resting.get(m.name, 0) > monotonic()):
            if message := await ask(user_id, model, messages, tools, choice, emit):
                return message
    raise Unavailable


async def ask(user_id: int, model: Model, messages, tools, choice, emit) -> dict | None:
    started, wrote = monotonic(), False

    def on_text(piece: str):
        nonlocal wrote
        wrote = True
        emit("text", text=piece)

    try:
        message, tokens = await stream(model, messages, tools, choice, on_text)
    except OpenAIError as error:
        log.warning("%s failed: %s %s", model.name, type(error).__name__, str(error)[:300])
    else:
        async with pool.connection() as conn:
            await conn.execute(
                "insert into llm_usage (user_id, model, input_tokens, output_tokens, seconds) values (%s, %s, %s, %s, %s)",
                (user_id, model.name, *tokens, monotonic() - started),
            )
        if message["content"].strip() or message.get("tool_calls"):
            return message
        log.warning("%s answered with nothing", model.name)
    _resting[model.name] = monotonic() + REST_SECONDS
    if wrote:
        emit("retract")  # take back the half answer before another model starts
    return None
