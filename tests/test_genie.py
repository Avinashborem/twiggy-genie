"""Genie end to end with a scripted fake model, so no API key is needed."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from app import rules
from app.db import session_scope
from app.models import Dish, Restaurant

SEEN_TOOLS: set[str] = set()


class FakeModel(BaseHTTPRequestHandler):
    """The user message "add <dish_id> <qty>" becomes add_to_cart then preview_order.
    Anything else gets a text reply. It even tries place_order when asked to "cheat"."""

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        SEEN_TOOLS.update(t["function"]["name"] for t in body["tools"])
        last = body["messages"][-1]
        call = None
        if last["role"] == "user" and last["content"].startswith("add "):
            _, dish_id, qty = last["content"].split()
            call = ("add_to_cart", {"dish_id": dish_id, "quantity": int(qty)})
        elif last["role"] == "user" and last["content"] == "cheat":
            call = ("place_order", {"confirmation_id": "cnf_x"})
        elif last["role"] == "tool" and '"restaurant_name"' in last["content"] and '"confirmation_id"' not in last["content"]:
            call = ("preview_order", {})
        message = {"role": "assistant", "content": "ok"}
        if call:
            message = {"role": "assistant", "content": None, "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": call[0], "arguments": json.dumps(call[1])}}]}
        data = json.dumps({"choices": [{"message": message}], "usage": {"prompt_tokens": 1}}).encode()
        self.send_response(200)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def client():
    model = ThreadingHTTPServer(("127.0.0.1", 0), FakeModel)
    threading.Thread(target=model.serve_forever, daemon=True).start()
    port = free_port()
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{tempfile.mkdtemp()}/genie.db", "LLM_API_KEY": "fake",
           "LLM_BASE_URL": f"http://127.0.0.1:{model.server_port}", "MCP_URL": f"http://127.0.0.1:{port}/mcp",
           "NO_PROXY": "127.0.0.1,localhost"}
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port)], env=env)
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=30) as http:
        for _ in range(100):
            try:
                http.get("/health")
                break
            except httpx.TransportError:
                time.sleep(0.2)
        yield http
    proc.terminate()
    proc.wait()
    model.shutdown()


def open_dish():
    with session_scope() as db:
        now = datetime.now(timezone.utc)
        for dish in db.query(Dish).join(Restaurant).filter(Restaurant.city == "Bengaluru").order_by(Dish.price):
            if rules.is_open_now(dish.restaurant, now):
                return dish.id
    pytest.skip("no restaurant is open at this hour")


def new_user(client):
    token = client.post("/api/eval/token", json={"diet": "nonveg", "allergens": [], "city": "Bengaluru"}).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def say(client, headers, text):
    response = client.post("/api/chat", json={"message": text}, headers=headers)
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def orders(client, headers):
    return client.get("/api/orders", headers=headers).json()


def test_order_only_after_yes(client):
    h, dish = new_user(client), open_dish()
    events = say(client, h, f"add {dish} 1")
    assert events[-1]["awaiting_confirmation"], events
    assert orders(client, h) == []
    say(client, h, "yes but make it cheaper")  # not a clear yes
    assert orders(client, h) == []
    say(client, h, "yes")  # the earlier preview was dropped
    assert orders(client, h) == []
    say(client, h, f"add {dish} 1")
    say(client, h, "Yes, place the order")
    assert len(orders(client, h)) == 1


def test_large_order_asks_twice(client):
    h = new_user(client)
    say(client, h, f"add {open_dish()} 40")
    say(client, h, "yes")
    assert orders(client, h) == []
    say(client, h, "yes")
    assert len(orders(client, h)) == 1


def test_model_cannot_place_orders(client):
    h = new_user(client)
    events = say(client, h, "cheat")
    result = next(e for e in events if e["type"] == "tool_result")
    assert not result["ok"]
    assert "place_order" not in SEEN_TOOLS
    assert client.get("/").status_code == 200
