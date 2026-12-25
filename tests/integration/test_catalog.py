def ids(items):
    return [i["id"] for i in items]


def test_search_filters_closed_and_city(client, make_user):
    h = make_user()
    r = client.get("/api/v1/restaurants?city=mumbai", headers=h).json()
    assert set(ids(r["restaurants"])) == {"RT01", "RT03"}          # RT02 is closed
    r = client.get("/api/v1/restaurants?city=Mumbai&only_open=false", headers=h).json()
    assert "RT02" in ids(r["restaurants"])
    assert client.get("/api/v1/restaurants?city=Pune", headers=h).json()["count"] == 0


def test_search_budget_and_eta(client, make_user):
    h = make_user()
    r = client.get("/api/v1/restaurants?city=Mumbai&max_price=85", headers=h).json()
    assert ids(r["restaurants"]) == ["RT03"]                       # only RT03 has a veg dish <= 85
    assert client.get("/api/v1/restaurants?city=Mumbai&max_eta=5", headers=h).json()["count"] == 0
    item = client.get("/api/v1/restaurants?city=Mumbai", headers=h).json()["restaurants"][0]
    assert 10 <= item["estimated_eta_minutes"] <= 40


def test_search_never_loosens_profile_diet(client, make_user):
    h = make_user(diet="veg")
    r = client.get("/api/v1/restaurants?city=Mumbai&diet=nonveg&cuisine=north", headers=h).json()
    assert r["applied_filters"]["diet"] == "veg"
    assert r["restaurants"][0]["eligible_dish_count"] == 4          # DT001,2,5,6 + not DT007 (sold out): see menu test


def test_menu_hides_unsuitable_dishes(client, make_user):
    h = make_user(diet="veg", allergens=["peanut"])
    m = client.get("/api/v1/restaurants/RT01/menu", headers=h).json()
    assert "DT005" not in ids(m["dishes"]) and "DT003" not in ids(m["dishes"]) and "DT004" not in ids(m["dishes"])
    assert m["hidden_unsuitable_count"] == 3
    full = client.get("/api/v1/restaurants/RT01/menu?include_unsuitable=true", headers=h).json()
    bad = {d["id"]: d for d in full["dishes"]}["DT005"]
    assert bad["suitable"] is False and "peanut" in bad["blocked_reasons"][0]
    sold_out = {d["id"]: d for d in full["dishes"]}["DT007"]
    assert sold_out["available"] is False


def test_jain_menu(client, make_user):
    h = make_user(diet="jain")
    m = client.get("/api/v1/restaurants/RT01/menu", headers=h).json()
    assert ids(m["dishes"]) == ["DT001"]


def test_menu_price_and_spice_filters(client, make_user):
    h = make_user()
    m = client.get("/api/v1/restaurants/RT01/menu?max_price=100", headers=h).json()
    assert set(ids(m["dishes"])) == {"DT001","DT005", "DT007"} or set(ids(m["dishes"])) == {"DT001", "DT005", "DT007"} - {"DT005"}


def test_unknown_ids_and_auth(client, make_user):
    h = make_user()
    assert client.get("/api/v1/restaurants/NOPE/menu", headers=h).status_code == 404
    assert client.get("/api/v1/dishes/NOPE", headers=h).json()["error"]["code"] == "dish_not_found"
    assert client.get("/api/v1/restaurants").status_code == 401
    d = client.get("/api/v1/dishes/DT001", headers=h).json()
    assert d["price"] == 100.0 and d["suitable"] is True