"""A minimal client for OpenAI-compatible chat completions."""
import asyncio

import httpx

from . import config
from .errors import AppError


async def complete(messages: list[dict], tools: list[dict]) -> tuple[dict, dict]:
    """Return (assistant message, token usage). Retries when the provider is busy."""
    if not config.LLM_API_KEY:
        raise AppError("LLM_NOT_CONFIGURED", "Set LLM_API_KEY on the server", 503)
    url = config.LLM_BASE_URL.rstrip("/") + "/chat/completions"
    body = {"model": config.LLM_MODEL, "messages": messages, "tools": tools}
    if config.LLM_REASONING_EFFORT:
        body["reasoning_effort"] = config.LLM_REASONING_EFFORT
    async with httpx.AsyncClient(timeout=config.LLM_TIMEOUT_SECONDS) as client:
        for attempt in range(5):
            try:
                response = await client.post(url, json=body,
                                             headers={"Authorization": f"Bearer {config.LLM_API_KEY}"})
            except httpx.TransportError as exc:  # timeout or dropped connection
                if attempt >= 2:
                    raise AppError("LLM_TIMEOUT", "The model is not responding. Please try again.", 504) from exc
                continue
            if response.status_code not in (429, 500, 502, 503) or attempt == 4:
                break
            # Free tiers say how long to wait; otherwise back off 2, 4, 8, 16 seconds.
            try:
                wait = float(response.headers["retry-after"])
            except (KeyError, ValueError):
                wait = 2 ** (attempt + 1)
            await asyncio.sleep(min(wait, 60))
    if response.status_code != 200:
        raise AppError("LLM_ERROR", f"Model provider returned {response.status_code}: {response.text[:200]}", 502)
    data = response.json()
    return data["choices"][0]["message"], data.get("usage") or {}
