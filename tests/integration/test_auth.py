PASSWORD = "Passw0rd!123"


def signup(client, email="a@example.com"):
    return client.post("/api/v1/auth/signup", json={
        "email": email, "password": PASSWORD, "city": "mumbai", "diet": "veg", "allergens": ["Peanut"],
    })


def test_signup_login_and_profile(client):
    r = signup(client)
    assert r.status_code == 201
    login = client.post("/api/v1/auth/login", json={"email": "a@example.com", "password": PASSWORD})
    assert login.status_code == 200
    token = login.json()["access_token"]
    p = client.get("/api/v1/profile", headers={"Authorization": f"Bearer {token}"})
    assert p.status_code == 200
    assert p.json()["city"] == "Mumbai"          # canonicalised
    assert p.json()["allergens"] == ["peanut"]   # normalised


def test_duplicate_signup_conflict(client):
    assert signup(client).status_code == 201
    r = signup(client)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "email_taken"


def test_wrong_password_rejected(client):
    signup(client)
    r = client.post("/api/v1/auth/login", json={"email": "a@example.com", "password": "nope-nope"})
    assert r.status_code == 401


def test_profile_requires_auth(client):
    assert client.get("/api/v1/profile").status_code == 401
    assert client.get("/api/v1/profile", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_profile_update(client):
    token = signup(client).json()["access_token"]
    h = {"Authorization": f"Bearer {token}"}
    r = client.put("/api/v1/profile", headers=h, json={
        "diet": "jain", "allergens": ["dairy", "tree nut"], "city": "Pune", "default_budget": 450})
    assert r.status_code == 200
    body = r.json()
    assert body["diet"] == "jain" and body["allergens"] == ["dairy", "tree_nut"] and body["default_budget"] == 450


def test_refresh_rotation_and_reuse_detection(client):
    pair = signup(client).json()
    old = pair["refresh_token"]
    r1 = client.post("/api/v1/auth/refresh", json={"refresh_token": old})
    assert r1.status_code == 200
    new = r1.json()["refresh_token"]
    assert new != old
    # replaying the rotated-out token is rejected AND revokes the whole chain
    replay = client.post("/api/v1/auth/refresh", json={"refresh_token": old})
    assert replay.status_code == 401 and replay.json()["error"]["code"] == "token_reuse"
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": new}).status_code == 401


def test_logout_revokes_refresh(client):
    pair = signup(client).json()
    assert client.post("/api/v1/auth/logout", json={"refresh_token": pair["refresh_token"]}).status_code == 204
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": pair["refresh_token"]}).status_code == 401