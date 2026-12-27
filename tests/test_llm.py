import asyncio

import httpx
import pytest

from app import config, llm
from app.errors import AppError


def run_with(monkeypatch, handler):
    real = httpx.AsyncClient
    monkeypatch.setattr(llm.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr(config, "LLM_API_KEY", "k")
    monkeypatch.setattr(config, "LLM_MODEL", "first")
    monkeypatch.setattr(config, "LLM_FALLBACK_MODELS", ["second"])

    async def no_wait(_):
        pass

    monkeypatch.setattr(llm.asyncio, "sleep", no_wait)
    return asyncio.run(llm.complete([], []))


def test_busy_model_falls_back(monkeypatch):
    def handler(request):
        if b'"first"' in request.content:
            return httpx.Response(503, text="high demand")
        return httpx.Response(200, json={"choices": [{"message": {"content": "hi"}}]})

    assert run_with(monkeypatch, handler)[0]["content"] == "hi"


def test_all_busy_gives_clean_message(monkeypatch):
    with pytest.raises(AppError) as info:
        run_with(monkeypatch, lambda request: httpx.Response(503, text="secret details"))
    assert info.value.code == "LLM_BUSY" and "secret" not in info.value.message
