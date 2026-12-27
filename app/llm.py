"""A minimal client for OpenAI-compatible chat completions, with fallback models."""
import asyncio
import logging

import httpx

from . import config
from .errors import AppError

ROUNDS = 3  # how many times to go through the whole model list
log = logging.getLogger("genie")


async def complete(messages: list[dict], tools: list[dict]) -> tuple[dict, dict]:
    """Return (assistant message, token usage). A busy model is replaced by the next one."""
    if not config.LLM_API_KEY:
        raise AppError("LLM_NOT_CONFIGURED", "Set LLM_API_KEY on the server", 503)
    url = config.LLM_BASE_URL.rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {config.LLM_API_KEY}"}
    models = [config.LLM_MODEL, *config.LLM_FALLBACK_MODELS]

    async with httpx.AsyncClient(timeout=config.LLM_TIMEOUT_SECONDS) as client:
        for round_number in range(ROUNDS):
            for model in models:
                body = {"model": model, "messages": messages, "tools": tools}
                if config.LLM_REASONING_EFFORT:
                    body["reasoning_effort"] = config.LLM_REASONING_EFFORT
                try:
                    response = await client.post(url, json=body, headers=headers)
                except httpx.TransportError as exc:  # timeout or dropped connection
                    log.warning("%s: %s", model, type(exc).__name__)
                    continue
                if response.status_code == 200:
                    data = response.json()
                    return data["choices"][0]["message"], data.get("usage") or {}
                log.warning("%s returned %s: %s", model, response.status_code, response.text[:300])
                if response.status_code in (401, 403):  # a bad key fails on every model
                    raise AppError("LLM_AUTH", "The model key was rejected. Check LLM_API_KEY.", 502)
            if round_number < ROUNDS - 1:
                await asyncio.sleep(3 * (round_number + 1))
    raise AppError("LLM_BUSY", "The assistant is busy right now. Please send that again in a minute.", 503)
