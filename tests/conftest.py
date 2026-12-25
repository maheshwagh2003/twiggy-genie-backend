import itertools
import os
import uuid
from decimal import Decimal

os.environ["DATABASE_URL"] = "postgresql+psycopg://postgres:postgres@localhost:5432/twiggy_genie_test"
os.environ["JWT_SECRET"] = "test-secret-test-secret-test-secret-123456"
os.environ["APP_ENV"] = "local"
os.environ["DELIVERY_FEE"] = "0"
os.environ["SIMULATOR_SPEED"] = "1.0"

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text


def _ensure_test_db() -> None:
    with psycopg.connect("postgresql://postgres:postgres@localhost:5432/postgres", autocommit=True) as conn:
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname = 'twiggy_genie_test'").fetchone():
            conn.execute("CREATE DATABASE twiggy_genie_test")


_ensure_test_db()

import app.models  # noqa: E402,F401
from app.database.base import Base  # noqa: E402
from app.database.connection import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import City, Dish, Restaurant  # noqa: E402


def _r(id, name, city, cuisine, rating, is_open=True):
    return dict(id=id, name=name, city=city, cuisine=cuisine, description="Test restaurant.",
                latitude=19.08, longitude=72.88, rating=Decimal(rating), open_hours="10:00-23:00",
                is_open=is_open, price_band=2)


def _d(id, rid, name, veg, jain, allergens, price, prep=10, available=True, spice=2):
    return dict(id=id, restaurant_id=rid, name=name, veg_type=veg, jain_friendly=jain, spice_level=spice,
                allergens=allergens, price=Decimal(price), prep_minutes=prep, rating=Decimal("4.0"),
                available=available)


SEED_RESTAURANTS = [
    _r("RT01", "Test Kitchen", "Mumbai", "North Indian", "4.5"),
    _r("RT02", "Closed Cafe", "Mumbai", "Desserts", "4.8", is_open=False),
    _r("RT03", "Other Place", "Mumbai", "Chinese", "4.0"),
]
SEED_DISHES = [
    _d("DT001", "RT01", "Plain Jain Dal", "veg", True, [], "100"),
    _d("DT002", "RT01", "Paneer Butter", "veg", False, ["dairy"], "150", prep=15),
    _d("DT003", "RT01", "Egg Curry", "egg", False, ["egg"], "120"),
    _d("DT004", "RT01", "Chicken Tikka", "nonveg", False, [], "300"),
    _d("DT005", "RT01", "Peanut Chaat", "veg", False, ["peanut"], "90"),
    _d("DT006", "RT01", "Royal Thali", "veg", False, [], "1500", prep=20),
    _d("DT007", "RT01", "Sold Out Sweet", "veg", False, [], "80", available=False),
    _d("DT101", "RT02", "Cafe Cake", "veg", False, [], "200"),
    _d("DT201", "RT03", "Veg Noodles", "veg", False, [], "80"),
]


def seed_catalog() -> None:
    with SessionLocal() as db:
        db.merge(City(name="Mumbai", latitude=19.07, longitude=72.87))
        for r in SEED_RESTAURANTS:
            db.merge(Restaurant(**r))
        db.flush()
        for d in SEED_DISHES:
            db.merge(Dish(**d))
        db.commit()


@pytest.fixture(scope="session", autouse=True)
def schema():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    seed_catalog()
    yield


@pytest.fixture(autouse=True)
def clean_state():
    yield
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE users CASCADE"))
    seed_catalog()  # undo any test that closed a restaurant / changed a price


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def make_user(client):
    counter = itertools.count()

    def _make(diet="veg", allergens=None, city="Mumbai", budget=None):
        body = {"email": f"u{next(counter)}-{uuid.uuid4().hex[:6]}@example.com", "password": "Passw0rd!123",
                "diet": diet, "allergens": allergens or [], "city": city}
        if budget is not None:
            body["default_budget"] = budget
        token = client.post("/api/v1/auth/signup", json=body).json()["access_token"]
        return {"Authorization": f"Bearer {token}"}

    return _make