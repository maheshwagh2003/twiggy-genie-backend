from datetime import timedelta

from sqlalchemy import select

from app.core.security import hash_token, utcnow
from app.database.connection import SessionLocal
from app.models import McpToken, UserProfile
from app.services.auth_service import resolve_mcp_token

BODY = {"diet": "veg", "allergens": ["peanut"], "city": "Mumbai", "budget": 500}


def test_each_call_creates_a_fresh_user_with_usable_token(client):
    t1 = client.post("/api/eval/token", json=BODY)
    t2 = client.post("/api/eval/token", json=BODY)
    assert t1.status_code == 200 and t2.status_code == 200
    a, b = t1.json()["token"], t2.json()["token"]
    assert a != b
    with SessionLocal() as db:
        u1, u2 = resolve_mcp_token(db, a), resolve_mcp_token(db, b)
        assert u1 and u2 and u1.id != u2.id
        prof = db.get(UserProfile, u1.id)
        assert prof.diet == "veg" and prof.allergens == ["peanut"] and prof.city == "Mumbai"
        assert float(prof.default_budget) == 500.0


def test_only_hash_is_stored(client):
    raw = client.post("/api/eval/token", json=BODY).json()["token"]
    with SessionLocal() as db:
        hashes = db.scalars(select(McpToken.token_hash)).all()
    assert raw not in hashes and hash_token(raw) in hashes


def test_unknown_expired_and_revoked_tokens_rejected(client):
    raw = client.post("/api/eval/token", json=BODY).json()["token"]
    with SessionLocal() as db:
        assert resolve_mcp_token(db, "not-a-real-token") is None
        rec = db.scalar(select(McpToken).where(McpToken.token_hash == hash_token(raw)))
        rec.expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
        assert resolve_mcp_token(db, raw) is None
        rec.expires_at = utcnow() + timedelta(days=1)
        rec.revoked_at = utcnow()
        db.commit()
        assert resolve_mcp_token(db, raw) is None


def test_validation(client):
    assert client.post("/api/eval/token", json={"diet": "carnivore"}).status_code == 422
    assert client.post("/api/eval/token", json={"diet": "veg", "budget": -5}).status_code == 422
    assert client.post("/api/eval/token", json={"diet": "veg", "allergens": "peanut"}).status_code == 422
    assert client.post("/api/eval/token", json={}).status_code == 422


def test_diet_aliases_and_defaults(client):
    r = client.post("/api/eval/token", json={"diet": "vegetarian"})
    assert r.status_code == 200
    r = client.post("/api/eval/token", json={"diet": "jain", "allergens": [], "city": "Delhi", "budget": 300})
    assert r.status_code == 200