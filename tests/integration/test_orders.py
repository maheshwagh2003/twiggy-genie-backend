from sqlalchemy import select, text

from app.core.security import hash_token
from app.database.connection import SessionLocal, engine
from app.models import OrderConfirmation


def sql(q, **p):
    with engine.begin() as c:
        c.execute(text(q), p)


def add(client, h, dish, qty=1):
    return client.post("/api/v1/cart/items", headers=h, json={"dish_id": dish, "quantity": qty})


def preview(client, h):
    return client.post("/api/v1/orders/preview", headers=h)


def place(client, h, conf, **extra):
    return client.post("/api/v1/orders", headers=h, json={"confirmation_id": conf, **extra})


def ready(client, user, dish="DT001", qty=1):
    add(client, user, dish, qty)
    return preview(client, user).json()["confirmation_id"]


def err(r):
    return r.json()["error"]["code"]


def test_full_flow(client, make_user):
    h = make_user()
    add(client, h, "DT001", 1)
    p = preview(client, h).json()
    assert p["total"] == 100.0 and 10 <= p["eta_minutes"] <= 40 and p["requires_high_value_confirmation"] is False
    o = place(client, h, p["confirmation_id"])
    assert o.status_code == 201
    order = o.json()
    assert order["status"] == "PLACED" and order["total"] == 100.0 and order["items"][0]["dish_name"] == "Plain Jain Dal"
    assert client.get("/api/v1/cart", headers=h).json()["items"] == []
    assert len(client.get("/api/v1/orders", headers=h).json()) == 1
    t = client.get(f"/api/v1/orders/{order['id']}/track", headers=h).json()
    assert t["status"] == "PLACED" and t["cancellable"] is True and [e["status"] for e in t["history"]] == ["PLACED"]


def test_preview_empty_cart(client, make_user):
    assert err(preview(client, make_user())) == "cart_empty"


def test_place_without_preview_or_with_garbage(client, make_user):
    h = make_user()
    add(client, h, "DT001")
    assert err(place(client, h, "x" * 43)) == "invalid_confirmation"
    assert place(client, h, "short").status_code == 422


def test_confirmation_is_single_use(client, make_user):
    h = make_user()
    conf = ready(client, h)
    assert place(client, h, conf).status_code == 201
    r = place(client, h, conf)
    assert r.status_code == 409 and err(r) == "confirmation_used"
    assert len(client.get("/api/v1/orders", headers=h).json()) == 1


def test_expired_confirmation(client, make_user):
    h = make_user()
    conf = ready(client, h)
    sql("UPDATE order_confirmations SET expires_at = now() - interval '1 second' WHERE token_hash = :h",
        h=hash_token(conf))
    assert err(place(client, h, conf)) == "confirmation_expired"


def test_cart_change_after_preview_invalidates(client, make_user):
    h = make_user()
    conf = ready(client, h)
    add(client, h, "DT001", 1)
    r = place(client, h, conf)
    assert r.status_code == 409 and err(r) == "confirmation_stale"
    fresh = preview(client, h).json()["confirmation_id"]
    assert place(client, h, fresh).status_code == 201


def test_new_preview_replaces_old_one(client, make_user):
    h = make_user()
    first = ready(client, h)
    second = preview(client, h).json()["confirmation_id"]
    assert err(place(client, h, first)) == "confirmation_expired"
    assert place(client, h, second).status_code == 201


def test_other_users_confirmation_rejected(client, make_user):
    a, b = make_user(), make_user()
    conf = ready(client, a)
    add(client, b, "DT001")
    assert err(place(client, b, conf)) == "invalid_confirmation"
    assert place(client, a, conf).status_code == 201


def test_only_hash_stored(client, make_user):
    conf = ready(client, make_user())
    with SessionLocal() as db:
        stored = db.scalars(select(OrderConfirmation.token_hash)).all()
    assert conf not in stored and hash_token(conf) in stored


def test_closed_restaurant_blocks_placement(client, make_user):
    h = make_user()
    conf = ready(client, h)
    sql("UPDATE restaurants SET is_open = false WHERE id = 'RT01'")
    r = place(client, h, conf)
    assert r.status_code == 422 and err(r) == "restaurant_closed"


def test_price_change_blocks_placement(client, make_user):
    h = make_user()
    conf = ready(client, h)
    sql("UPDATE dishes SET price = 120 WHERE id = 'DT001'")
    r = place(client, h, conf)
    assert r.status_code == 409 and err(r) == "price_changed"
    # cart view re-syncs the price, and a fresh preview works at the new price
    assert client.get("/api/v1/cart", headers=h).json()["total"] == 120.0
    assert preview(client, h).json()["total"] == 120.0


def test_allergen_change_blocks_placement(client, make_user):
    h = make_user(allergens=["dairy"])
    conf = ready(client, h)
    sql("""UPDATE dishes SET allergens = '["dairy"]'::jsonb WHERE id = 'DT001'""")
    assert err(place(client, h, conf)) == "allergen_violation"


def test_high_value_needs_second_confirmation(client, make_user):
    h = make_user()
    add(client, h, "DT006", 2)                       # 3000
    p = preview(client, h).json()
    assert p["total"] == 3000.0 and p["requires_high_value_confirmation"] is True
    r = place(client, h, p["confirmation_id"])
    assert r.status_code == 409 and err(r) == "high_value_confirmation_required"
    assert place(client, h, p["confirmation_id"], confirm_high_value=True).status_code == 201   # id still unused


def test_budget_blocks_preview_when_profile_budget_lowered(client, make_user):
    h = make_user(budget=500)
    add(client, h, "DT001", 3)
    client.put("/api/v1/profile", headers=h, json={"diet": "veg", "allergens": [], "city": "Mumbai", "default_budget": 200})
    assert err(preview(client, h)) == "budget_exceeded"


def test_cancel_flow(client, make_user):
    h = make_user()
    oid = place(client, h, ready(client, h)).json()["id"]
    c = client.post(f"/api/v1/orders/{oid}/cancel", headers=h)
    assert c.status_code == 200 and c.json()["status"] == "CANCELLED"
    assert err(client.post(f"/api/v1/orders/{oid}/cancel", headers=h)) == "already_cancelled"
    t = client.get(f"/api/v1/orders/{oid}/track", headers=h).json()
    assert t["status"] == "CANCELLED" and t["cancellable"] is False
    assert [e["status"] for e in t["history"]] == ["PLACED", "CANCELLED"]


def test_cannot_cancel_once_preparing(client, make_user):
    h = make_user()
    oid = place(client, h, ready(client, h)).json()["id"]
    sql("UPDATE orders SET created_at = now() - interval '10 minutes'")
    r = client.post(f"/api/v1/orders/{oid}/cancel", headers=h)
    assert r.status_code == 409 and err(r) == "not_cancellable"


def test_time_derived_status_survives_restart(client, make_user):
    """No background worker: an old order simply reads as DELIVERED with full history."""
    h = make_user()
    oid = place(client, h, ready(client, h)).json()["id"]
    sql("UPDATE orders SET created_at = now() - interval '3 hours'")
    sql("UPDATE order_status_history SET occurred_at = occurred_at - interval '3 hours'")
    t = client.get(f"/api/v1/orders/{oid}/track", headers=h).json()
    assert t["status"] == "DELIVERED" and t["remaining_minutes"] == 0
    assert [e["status"] for e in t["history"]] == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    assert client.get(f"/api/v1/orders/{oid}/track", headers=h).json()["history"] == t["history"]   # idempotent


def test_orders_are_private(client, make_user):
    a, b = make_user(), make_user()
    oid = place(client, a, ready(client, a)).json()["id"]
    for path in (f"/api/v1/orders/{oid}", f"/api/v1/orders/{oid}/track"):
        assert client.get(path, headers=b).status_code == 404
    assert client.post(f"/api/v1/orders/{oid}/cancel", headers=b).status_code == 404