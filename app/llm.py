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
    async with httpx.AsyncClient(timeout=60) as client:
        for attempt in range(4):
            response = await client.post(url, json=body,
                                         headers={"Authorization": f"Bearer {config.LLM_API_KEY}"})
            if response.status_code not in (429, 500, 502, 503) or attempt == 3:
                break
            await asyncio.sleep(2 ** (attempt + 1))
    if response.status_code != 200:
        raise AppError("LLM_ERROR", f"Model provider returned {response.status_code}: {response.text[:200]}", 502)
    data = response.json()
    return data["choices"][0]["message"], data.get("usage") or {}
