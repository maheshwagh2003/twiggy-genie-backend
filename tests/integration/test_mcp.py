import itertools

import pytest

_ids = itertools.count(1)
HDR = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
EXPECTED_TOOLS = {"search_restaurants", "get_menu", "add_to_cart", "view_cart",
                  "preview_order", "place_order", "track_order", "cancel_order"}


def eval_token(client, **kw):
    body = {"diet": "veg", "allergens": [], "city": "Mumbai", "budget": 5000, **kw}
    return client.post("/api/eval/token", json=body).json()["token"]


def rpc(client, token, method, params=None):
    headers = dict(HDR)
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return client.post("/mcp", headers=headers,
                       json={"jsonrpc": "2.0", "id": next(_ids), "method": method, "params": params or {}})


def call(client, token, name, args=None):
    """returns (is_error, structured_content, text)"""
    r = rpc(client, token, "tools/call", {"name": name, "arguments": args or {}})
    assert r.status_code == 200, r.text
    res = r.json()["result"]
    text = " ".join(c.get("text", "") for c in res.get("content", []))
    return res.get("isError", False), res.get("structuredContent"), text


# ---------- authentication ----------
def test_requires_bearer_token(client):
    assert rpc(client, None, "tools/list").status_code == 401
    r = rpc(client, "not-a-real-token", "tools/list")
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"
    r = client.post("/mcp", headers={**HDR, "Authorization": "Basic abc"},
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert r.status_code == 401


def test_other_routes_unaffected(client):
    assert client.get("/health").status_code == 200
    assert client.get("/nope").status_code == 404
    assert client.get("/api/v1/profile").status_code == 401   # REST auth still works


def test_eval_token_works_immediately(client):
    assert rpc(client, eval_token(client), "tools/list").status_code == 200


# ---------- tool surface ----------
def test_exactly_eight_typed_tools(client):
    tools = rpc(client, eval_token(client), "tools/list").json()["result"]["tools"]
    assert {t["name"] for t in tools} == EXPECTED_TOOLS and len(tools) == 8
    for t in tools:
        assert t["inputSchema"]["type"] == "object"
        assert "user_id" not in t["inputSchema"].get("properties", {})   # identity never comes from arguments
        assert t.get("outputSchema"), f"{t['name']} has no output schema"


# ---------- full flow through MCP ----------
def test_full_order_flow(client):
    tok = eval_token(client)
    err, s, _ = call(client, tok, "search_restaurants", {"city": "Mumbai"})
    assert not err and {r["id"] for r in s["restaurants"]} == {"RT01", "RT03"}

    err, s, _ = call(client, tok, "get_menu", {"restaurant_id": "RT01"})
    assert not err and "DT001" in {d["id"] for d in s["dishes"]}

    err, s, _ = call(client, tok, "add_to_cart", {"dish_id": "DT001", "quantity": 2})
    assert not err and s["total"] == 200.0
    err, s, _ = call(client, tok, "view_cart")
    assert s["total"] == 200.0 and s["items"][0]["quantity"] == 2

    err, p, _ = call(client, tok, "preview_order")
    assert not err and p["total"] == 200.0 and p["confirmation_id"]

    err, o, _ = call(client, tok, "place_order", {"confirmation_id": p["confirmation_id"]})
    assert not err and o["status"] == "PLACED"

    err, t, _ = call(client, tok, "track_order")            # defaults to the latest order
    assert not err and t["order_id"] == o["id"] and t["cancellable"] is True
    err, c, _ = call(client, tok, "cancel_order", {"order_id": o["id"]})
    assert not err and c["status"] == "CANCELLED"


# ---------- guardrails and errors surface as tool errors ----------
def test_guardrails_through_mcp(client):
    tok = eval_token(client, allergens=["peanut"])
    err, _, text = call(client, tok, "add_to_cart", {"dish_id": "DT005"})
    assert err and "[allergen_violation]" in text
    err, _, text = call(client, tok, "add_to_cart", {"dish_id": "DT101"})
    assert err and "[restaurant_closed]" in text
    err, _, text = call(client, tok, "add_to_cart", {"dish_id": "DT004"})
    assert err and "[diet_violation]" in text


def test_place_order_needs_a_real_confirmation(client):
    tok = eval_token(client)
    call(client, tok, "add_to_cart", {"dish_id": "DT001"})
    err, _, text = call(client, tok, "place_order", {"confirmation_id": "fabricated-confirmation-id"})
    assert err and "[invalid_confirmation]" in text
    err, _, p = call(client, tok, "preview_order")
    _, p, _ = call(client, tok, "preview_order")
    call(client, tok, "place_order", {"confirmation_id": p["confirmation_id"]})
    err, _, text = call(client, tok, "place_order", {"confirmation_id": p["confirmation_id"]})
    assert err and "[confirmation_used]" in text


def test_invalid_arguments(client):
    tok = eval_token(client)
    assert call(client, tok, "add_to_cart", {"dish_id": "DT001", "quantity": 0})[0] is True
    err, _, text = call(client, tok, "track_order", {"order_id": "not-a-uuid"})
    assert err and "[invalid_id]" in text
    err, _, text = call(client, tok, "track_order")
    assert err and "[order_not_found]" in text
    err, _, text = call(client, tok, "search_restaurants", {"diet": "carnivore"})
    assert err and "validation_error" in text


# ---------- identity isolation ----------
def test_users_are_isolated_across_sequential_requests(client):
    a, b = eval_token(client), eval_token(client)
    call(client, a, "add_to_cart", {"dish_id": "DT001", "quantity": 3})
    assert call(client, b, "view_cart")[1]["items"] == []        # b never sees a's cart (no context leakage)
    assert call(client, a, "view_cart")[1]["item_count"] == 3
    _, p, _ = call(client, a, "preview_order")
    err, _, text = call(client, b, "place_order", {"confirmation_id": p["confirmation_id"]})
    assert err and "[invalid_confirmation]" in text               # a's confirmation is useless to b


def test_revoked_token_stops_working(client):
    from sqlalchemy import text as sql
    from app.database.connection import engine
    tok = eval_token(client)
    assert rpc(client, tok, "tools/list").status_code == 200
    with engine.begin() as c:
        c.execute(sql("UPDATE mcp_tokens SET revoked_at = now()"))
    assert rpc(client, tok, "tools/list").status_code == 401
    

def test_search_accepts_common_aliases(client):
    tok = eval_token(client, diet="nonveg")
    err, s, _ = call(client, tok, "search_restaurants", {"location": "mumbai", "veg": True, "budget": 85, "max_eta": 60})
    assert not err and [r["id"] for r in s["restaurants"]] == ["RT03"]
    assert s["applied_filters"]["diet"] == "veg"          # veg=true tightens the profile diet


def test_city_alias_and_text_query(client):
    tok = eval_token(client)
    _, s, _ = call(client, tok, "search_restaurants", {"city": "Bombay"})
    assert {r["id"] for r in s["restaurants"]} == {"RT01", "RT03"}
    _, s, _ = call(client, tok, "search_restaurants", {"city": "Mumbai", "query": "noodles"})
    assert [r["id"] for r in s["restaurants"]] == ["RT03"]


def test_broad_allergen_term_blocks_specific_dish(client):
    tok = eval_token(client, allergens=["nuts"])
    err, _, text = call(client, tok, "add_to_cart", {"dish_id": "DT005"})   # peanut chaat
    assert err and "[allergen_violation]" in text