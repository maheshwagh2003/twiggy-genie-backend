import itertools
import json

from app.agent.llm_provider import LLMProvider, TextDelta, ToolCall

_n = itertools.count()


class Scripted(LLMProvider):
    """Plays back a fixed list of LLM responses (one list of events per LLM call)."""
    name = "scripted"

    def __init__(self, steps):
        self.steps = list(steps)
        self.seen = []

    async def stream(self, messages, tools):
        self.seen.append(messages)
        for ev in self.steps.pop(0):   # IndexError if the agent loops more than scripted -> error event -> HTTP 502
            yield ev


def tc(name, **args):
    return ToolCall(f"call_{next(_n)}", name, json.dumps(args))


def new_session(client, h):
    return client.post("/api/v1/chat/sessions", headers=h).json()["id"]


def say(client, monkeypatch, h, sid, text, steps, action=None):
    provider = Scripted(steps)
    monkeypatch.setattr("app.api.v1.chat.get_provider", lambda: provider)
    r = client.post(f"/api/v1/chat/sessions/{sid}/messages?stream=false", headers=h,
                    json={"content": text, "action": action})
    assert r.status_code == 200, r.text
    return r.json()


def orders(client, h):
    return client.get("/api/v1/orders", headers=h).json()


def preview_turn(client, mp, h, sid, dish="DT001", qty=1):
    return say(client, mp, h, sid, "I'd like to order", [
        [tc("add_to_cart", dish_id=dish, quantity=qty), tc("preview_order")], [TextDelta("Here is your preview. Confirm?")]])


def test_agent_uses_tools_and_persists_history(client, make_user, monkeypatch):
    h = make_user()
    sid = new_session(client, h)
    out = say(client, monkeypatch, h, sid, "add two dal",
              [[tc("add_to_cart", dish_id="DT001", quantity=2)], [TextDelta("Added "), TextDelta("2 dals.")]])
    assert out["message"] == "Added 2 dals." and out["tool_calls"][0]["ok"] is True
    assert client.get("/api/v1/cart", headers=h).json()["total"] == 200.0
    msgs = client.get(f"/api/v1/chat/sessions/{sid}/messages", headers=h).json()
    assert [m["role"] for m in msgs] == ["user", "assistant", "tool", "assistant"]
    assert msgs[2]["data"]["ok"] is True and msgs[2]["data"]["payload"]["total"] == 200.0


def test_follow_up_turn_sees_earlier_tool_results(client, make_user, monkeypatch):
    h = make_user()
    sid = new_session(client, h)
    say(client, monkeypatch, h, sid, "show cart", [[tc("view_cart")], [TextDelta("Empty.")]])
    provider = Scripted([[TextDelta("ok")]])
    monkeypatch.setattr("app.api.v1.chat.get_provider", lambda: provider)
    client.post(f"/api/v1/chat/sessions/{sid}/messages?stream=false", headers=h, json={"content": "and now?"})
    roles = [m["role"] for m in provider.seen[0]]
    assert roles == ["system", "user", "assistant", "tool", "assistant", "user"]
    assert "Diet: veg" in provider.seen[0][0]["content"]


def test_sse_stream_events(client, make_user, monkeypatch):
    h = make_user()
    sid = new_session(client, h)
    provider = Scripted([[tc("view_cart")], [TextDelta("Your cart "), TextDelta("is empty.")]])
    monkeypatch.setattr("app.api.v1.chat.get_provider", lambda: provider)
    r = client.post(f"/api/v1/chat/sessions/{sid}/messages", headers=h, json={"content": "cart?"})
    assert r.headers["content-type"].startswith("text/event-stream")
    types = [line[7:] for line in r.text.splitlines() if line.startswith("event: ")]
    assert types[0] == "user_message" and types[-1] == "done"
    assert types.count("tool_start") == 1 and types.count("tool_result") == 1 and types.count("text") == 2


def test_guardrail_refusal_reaches_the_model_and_cart_stays_empty(client, make_user, monkeypatch):
    h = make_user(allergens=["peanut"])
    sid = new_session(client, h)
    out = say(client, monkeypatch, h, sid, "add the peanut chaat",
              [[tc("add_to_cart", dish_id="DT005")], [TextDelta("I can't add that, it contains peanut.")]])
    call = out["tool_calls"][0]
    assert call["ok"] is False and call["error"]["code"] == "allergen_violation"
    assert client.get("/api/v1/cart", headers=h).json()["items"] == []


def test_cannot_preview_and_place_in_the_same_turn(client, make_user, monkeypatch):
    h = make_user()
    sid = new_session(client, h)
    out = say(client, monkeypatch, h, sid, "order dal now", [
        [tc("add_to_cart", dish_id="DT001"), tc("preview_order"), tc("place_order")], [TextDelta("Please confirm.")]])
    assert out["tool_calls"][2]["error"]["code"] == "awaiting_user_confirmation"
    assert orders(client, h) == []


def test_non_approval_reply_cannot_place(client, make_user, monkeypatch):
    h = make_user()
    sid = new_session(client, h)
    preview_turn(client, monkeypatch, h, sid)
    out = say(client, monkeypatch, h, sid, "show me something cheaper",
              [[tc("place_order")], [TextDelta("Let me find cheaper options first.")]])
    assert out["tool_calls"][0]["error"]["code"] == "explicit_confirmation_required"
    assert orders(client, h) == []


def test_explicit_yes_places_order_even_if_model_invents_arguments(client, make_user, monkeypatch):
    h = make_user()
    sid = new_session(client, h)
    preview_turn(client, monkeypatch, h, sid)
    out = say(client, monkeypatch, h, sid, "Yes, confirm.", [
        [tc("place_order", confirmation_id="fabricated-by-the-model")], [TextDelta("Order placed!")]])
    assert out["tool_calls"][0]["ok"] is True and out["tool_calls"][0]["data"]["status"] == "PLACED"
    assert len(orders(client, h)) == 1


def test_confirm_button_action(client, make_user, monkeypatch):
    h = make_user()
    sid = new_session(client, h)
    preview_turn(client, monkeypatch, h, sid)
    out = say(client, monkeypatch, h, sid, "", [[tc("place_order")], [TextDelta("Done.")]], action="confirm_order")
    assert out["tool_calls"][0]["ok"] is True
    assert len(orders(client, h)) == 1


def test_cart_change_in_chat_cancels_the_pending_preview(client, make_user, monkeypatch):
    h = make_user()
    sid = new_session(client, h)
    preview_turn(client, monkeypatch, h, sid)
    out = say(client, monkeypatch, h, sid, "yes", [
        [tc("add_to_cart", dish_id="DT001"), tc("place_order")], [TextDelta("Let me re-preview.")]])
    assert out["tool_calls"][1]["error"]["code"] == "no_preview"
    assert orders(client, h) == []


def test_cart_change_outside_chat_makes_confirmation_stale(client, make_user, monkeypatch):
    h = make_user()
    sid = new_session(client, h)
    preview_turn(client, monkeypatch, h, sid)
    client.post("/api/v1/cart/items", headers=h, json={"dish_id": "DT001", "quantity": 1})   # e.g. the cart panel
    out = say(client, monkeypatch, h, sid, "yes", [[tc("place_order")], [TextDelta("Cart changed, previewing again.")]])
    assert out["tool_calls"][0]["error"]["code"] == "confirmation_stale"
    assert orders(client, h) == []


def test_high_value_needs_a_second_approval_in_a_later_message(client, make_user, monkeypatch):
    h = make_user()
    sid = new_session(client, h)
    preview_turn(client, monkeypatch, h, sid, dish="DT006", qty=2)            # Rs 3000
    out = say(client, monkeypatch, h, sid, "yes", [
        [tc("place_order")], [tc("place_order")], [TextDelta("That's above Rs 2000. Confirm again?")]])
    assert [c["error"]["code"] for c in out["tool_calls"]] == ["high_value_confirmation_required"] * 2
    assert orders(client, h) == []                       # retrying inside the same turn cannot bypass it
    out = say(client, monkeypatch, h, sid, "Yes, confirm", [[tc("place_order")], [TextDelta("Placed.")]])
    assert out["tool_calls"][0]["ok"] is True and out["tool_calls"][0]["data"]["total"] == 3000.0


def test_model_never_receives_the_confirmation_id(client, make_user, monkeypatch):
    h = make_user()
    sid = new_session(client, h)
    preview_turn(client, monkeypatch, h, sid)
    msgs = client.get(f"/api/v1/chat/sessions/{sid}/messages", headers=h).json()
    tool_rows = [m for m in msgs if m["role"] == "tool"]
    assert tool_rows and all("confirmation_id" not in json.dumps(m["data"]) for m in tool_rows)


def test_sessions_are_private(client, make_user, monkeypatch):
    a, b = make_user(), make_user()
    sid = new_session(client, a)
    monkeypatch.setattr("app.api.v1.chat.get_provider", lambda: Scripted([[TextDelta("x")]]))
    assert client.post(f"/api/v1/chat/sessions/{sid}/messages", headers=b, json={"content": "hi"}).status_code == 404
    assert client.get(f"/api/v1/chat/sessions/{sid}/messages", headers=b).status_code == 404
    assert client.get("/api/v1/chat/sessions", headers=b).json() == []


def test_unconfigured_llm_returns_503(client, make_user, monkeypatch):
    from app.core.exceptions import AppError

    def boom():
        raise AppError("LLM_API_KEY is not set", code="llm_not_configured", status_code=503)
    monkeypatch.setattr("app.api.v1.chat.get_provider", boom)
    h = make_user()
    r = client.post(f"/api/v1/chat/sessions/{new_session(client, h)}/messages", headers=h, json={"content": "hi"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "llm_not_configured"