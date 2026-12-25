import pytest


def add(client, h, dish, qty=1):
    return client.post("/api/v1/cart/items", headers=h, json={"dish_id": dish, "quantity": qty})


def test_add_view_and_merge(client, make_user):
    h = make_user()
    r = add(client, h, "DT001", 2)
    assert r.status_code == 201
    body = r.json()
    assert body["total"] == 200.0 and body["restaurant"]["id"] == "RT01" and body["items"][0]["quantity"] == 2
    assert add(client, h, "DT001", 1).json()["items"][0]["quantity"] == 3
    assert client.get("/api/v1/cart", headers=h).json()["total"] == 300.0


def test_empty_cart(client, make_user):
    body = client.get("/api/v1/cart", headers=make_user()).json()
    assert body["items"] == [] and body["total"] == 0.0 and body["cart_id"] is None


@pytest.mark.parametrize("profile,dish,code", [
    ({"allergens": ["peanut"]}, "DT005", "allergen_violation"),
    ({"diet": "eggetarian", "allergens": ["egg"]}, "DT003", "allergen_violation"),
    ({"diet": "veg"}, "DT004", "diet_violation"),
    ({"diet": "veg"}, "DT003", "diet_violation"),
    ({"diet": "jain"}, "DT002", "diet_violation"),
    ({}, "DT101", "restaurant_closed"),
    ({}, "DT007", "dish_unavailable"),
])
def test_guardrails_block_add(client, make_user, profile, dish, code):
    r = add(client, make_user(**profile), dish)
    assert r.status_code == 422 and r.json()["error"]["code"] == code
    assert client.get("/api/v1/cart", headers=make_user()).json()["items"] == []


def test_unknown_dish_and_quantity_validation(client, make_user):
    h = make_user()
    assert add(client, h, "NOPE").status_code == 404
    assert add(client, h, "DT001", 0).status_code == 422
    assert add(client, h, "DT001", 21).status_code == 422
    add(client, h, "DT001", 20)
    assert add(client, h, "DT001", 1).json()["error"]["code"] == "quantity_limit"


def test_single_restaurant_rule(client, make_user):
    h = make_user()
    add(client, h, "DT001")
    r = add(client, h, "DT201")
    assert r.status_code == 409 and r.json()["error"]["code"] == "restaurant_mismatch"


def test_update_remove_clear_and_version(client, make_user):
    h = make_user()
    c1 = add(client, h, "DT001").json()
    item = c1["items"][0]["id"]
    c2 = client.patch(f"/api/v1/cart/items/{item}", headers=h, json={"quantity": 3}).json()
    assert c2["total"] == 300.0 and c2["version"] > c1["version"]
    c3 = client.delete(f"/api/v1/cart/items/{item}", headers=h).json()
    assert c3["items"] == [] and c3["restaurant"] is None
    add(client, h, "DT201")                         # restaurant lock released, so a new restaurant is fine
    assert client.delete("/api/v1/cart", headers=h).json()["items"] == []


def test_budget_enforced(client, make_user):
    h = make_user(budget=250)
    assert add(client, h, "DT001", 2).status_code == 201           # 200
    r = add(client, h, "DT002")                                    # 350 > 250
    assert r.status_code == 422 and r.json()["error"]["code"] == "budget_exceeded"


def test_cart_isolation_between_users(client, make_user):
    a, b = make_user(), make_user()
    item = add(client, a, "DT001").json()["items"][0]["id"]
    assert client.patch(f"/api/v1/cart/items/{item}", headers=b, json={"quantity": 2}).status_code == 404
    assert client.delete(f"/api/v1/cart/items/{item}", headers=b).status_code == 404
    assert client.get("/api/v1/cart", headers=b).json()["items"] == []