import itertools
import json

from sqlalchemy import text

from app.agent.llm_provider import LLMProvider, TextDelta
from app.database.connection import engine


class Scripted(LLMProvider):
    name = "scripted"

    def __init__(self, steps):
        self.steps, self.seen = list(steps), []

    async def stream(self, messages, tools):
        self.seen.append(messages)
        for ev in self.steps.pop(0):
            yield ev


def place_order(client, h, dish="DT001", qty=1):
    client.post("/api/v1/cart/items", headers=h, json={"dish_id": dish, "quantity": qty})
    conf = client.post("/api/v1/orders/preview", headers=h).json()["confirmation_id"]
    r = client.post("/api/v1/orders", headers=h, json={"confirmation_id": conf})
    assert r.status_code == 201
    return r.json()["id"]


def test_order_stream_emits_status_then_done(client, make_user):
    h = make_user()
    oid = place_order(client, h)
    with engine.begin() as c:
        c.execute(text("UPDATE orders SET created_at = now() - interval '3 hours'"))
    r = client.get(f"/api/v1/orders/{oid}/stream", headers=h)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    assert "event: status" in r.text and "DELIVERED" in r.text and "event: done" in r.text


def test_order_stream_is_private(client, make_user):
    a, b = make_user(), make_user()
    oid = place_order(client, a)
    assert client.get(f"/api/v1/orders/{oid}/stream", headers=b).status_code == 404


def _system_prompt(client, monkeypatch, h):
    provider = Scripted([[TextDelta("ok")]])
    monkeypatch.setattr("app.api.v1.chat.get_provider", lambda: provider)
    sid = client.post("/api/v1/chat/sessions", headers=h).json()["id"]
    assert client.post(f"/api/v1/chat/sessions/{sid}/messages?stream=false", headers=h,
                       json={"content": "my usual please"}).status_code == 200
    return provider.seen[0][0]["content"]


def test_usual_orders_appear_in_the_system_prompt(client, make_user, monkeypatch):
    h = make_user()
    assert "past orders" not in _system_prompt(client, monkeypatch, h)
    place_order(client, h, qty=2)
    system = _system_prompt(client, monkeypatch, h)
    assert "Test Kitchen" in system and "DT001" in system and "x2" in system


def test_cancelled_orders_are_not_remembered(client, make_user, monkeypatch):
    h = make_user()
    oid = place_order(client, h)
    assert client.post(f"/api/v1/orders/{oid}/cancel", headers=h).status_code == 200
    assert "past orders" not in _system_prompt(client, monkeypatch, h)