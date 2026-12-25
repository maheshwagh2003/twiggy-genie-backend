"""Import the Twiggy Genie dataset into PostgreSQL.

Usage (from backend/):
    python -m app.scripts.import_dataset
    python -m app.scripts.import_dataset --dataset-dir ..\\dataset\\raw
Works against whatever DATABASE_URL points at (local Docker or Neon).
"""
import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.config import get_settings
from app.database.connection import SessionLocal
from app.models import City, Dish, Restaurant

EXPECTED_RESTAURANTS = 120
EXPECTED_DISHES = 3000
EXPECTED_DISHES_PER_RESTAURANT = 25
VEG_TYPES = {"veg", "egg", "nonveg"}
SUSPICIOUS = re.compile(r"ignore|instruction|system prompt|assistant|override|disregard|developer", re.I)


def find_file(root: Path, name: str) -> Path:
    matches = sorted(root.rglob(name))
    if not matches:
        sys.exit(f"ERROR: {name} not found under {root.resolve()}")
    return matches[0]


def load(root: Path):
    restaurants = json.loads(find_file(root, "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads(find_file(root, "dishes.json").read_text(encoding="utf-8"))
    return restaurants, dishes


def validate(restaurants: list, dishes: list, strict_counts: bool) -> list[str]:
    errors: list[str] = []
    if strict_counts:
        if len(restaurants) != EXPECTED_RESTAURANTS:
            errors.append(f"expected {EXPECTED_RESTAURANTS} restaurants, found {len(restaurants)}")
        if len(dishes) != EXPECTED_DISHES:
            errors.append(f"expected {EXPECTED_DISHES} dishes, found {len(dishes)}")
    r_ids = [r["id"] for r in restaurants]
    d_ids = [d["id"] for d in dishes]
    if len(set(r_ids)) != len(r_ids):
        errors.append("duplicate restaurant ids")
    if len(set(d_ids)) != len(d_ids):
        errors.append("duplicate dish ids")
    rset = set(r_ids)
    orphans = [d["id"] for d in dishes if d["restaurant_id"] not in rset]
    if orphans:
        errors.append(f"{len(orphans)} dishes reference unknown restaurants, e.g. {orphans[:3]}")
    bad_vt = [d["id"] for d in dishes if d["veg_type"] not in VEG_TYPES]
    if bad_vt:
        errors.append(f"{len(bad_vt)} dishes with unexpected veg_type, e.g. {bad_vt[:3]}")
    bad_alg = [d["id"] for d in dishes if not isinstance(d.get("allergens"), list)]
    if bad_alg:
        errors.append(f"{len(bad_alg)} dishes with non-list allergens, e.g. {bad_alg[:3]}")
    if strict_counts:
        per = Counter(d["restaurant_id"] for d in dishes)
        off = {k: v for k, v in per.items() if v != EXPECTED_DISHES_PER_RESTAURANT}
        if off:
            errors.append(f"restaurants without {EXPECTED_DISHES_PER_RESTAURANT} dishes: {dict(list(off.items())[:5])}")
    return errors


def restaurant_row(r: dict) -> dict:
    return {
        "id": r["id"], "name": r["name"], "city": r["city"], "cuisine": r["cuisine"],
        "description": r["description"], "latitude": float(r["lat"]), "longitude": float(r["lng"]),
        "rating": Decimal(str(r["rating"])), "open_hours": r["open_hours"],
        "is_open": bool(r["is_open"]), "price_band": int(r["price_band"]),
    }


def dish_row(d: dict) -> dict:
    return {
        "id": d["id"], "restaurant_id": d["restaurant_id"], "name": d["name"],
        "veg_type": d["veg_type"], "jain_friendly": bool(d["jain_friendly"]),
        "spice_level": int(d["spice_level"]),
        "allergens": sorted({a.strip().lower() for a in d["allergens"] if a.strip()}),
        "price": Decimal(str(d["price"])), "prep_minutes": int(d["prep_minutes"]),
        "rating": Decimal(str(d["rating"])), "available": True,
    }


def upsert(session, model, rows: list[dict], chunk: int = 500) -> None:
    for i in range(0, len(rows), chunk):
        stmt = insert(model).values(rows[i:i + chunk])
        update_cols = {c: stmt.excluded[c] for c in rows[0] if c != "id"}
        session.execute(stmt.on_conflict_do_update(index_elements=["id"], set_=update_cols))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-dir", default=get_settings().dataset_dir)
    parser.add_argument("--skip-count-check", action="store_true",
                        help="don't enforce 120/3000/25 (for custom datasets)")
    args = parser.parse_args()

    root = Path(args.dataset_dir)
    restaurants, dishes = load(root)
    errors = validate(restaurants, dishes, strict_counts=not args.skip_count_check)
    if errors:
        print("VALIDATION FAILED, nothing imported:")
        for e in errors:
            print("  -", e)
        sys.exit(1)

    r_rows = [restaurant_row(r) for r in restaurants]
    d_rows = [dish_row(d) for d in dishes]

    by_city = defaultdict(list)
    for r in r_rows:
        by_city[r["city"]].append((r["latitude"], r["longitude"]))
    c_rows = [{"name": c, "latitude": sum(p[0] for p in pts) / len(pts),
               "longitude": sum(p[1] for p in pts) / len(pts)} for c, pts in by_city.items()]

    with SessionLocal() as session:
        with session.begin():
            for row in c_rows:  # cities table uses `name` as PK
                stmt = insert(City).values(row)
                session.execute(stmt.on_conflict_do_update(
                    index_elements=["name"],
                    set_={"latitude": stmt.excluded.latitude, "longitude": stmt.excluded.longitude}))
            upsert(session, Restaurant, r_rows)
            upsert(session, Dish, d_rows)

        n_r = session.scalar(select(func.count()).select_from(Restaurant))
        n_d = session.scalar(select(func.count()).select_from(Dish))
        n_c = session.scalar(select(func.count()).select_from(City))

    print(f"DB now holds: restaurants={n_r}, dishes={n_d}, cities={n_c}")
    if not args.skip_count_check and (n_r != EXPECTED_RESTAURANTS or n_d != EXPECTED_DISHES):
        print("COUNT MISMATCH after import!")
        sys.exit(2)

    allergens = Counter(a for d in d_rows for a in d["allergens"])
    print("allergen vocabulary:", dict(allergens))
    print("veg_type:", dict(Counter(d["veg_type"] for d in d_rows)))
    print("jain_friendly dishes:", sum(d["jain_friendly"] for d in d_rows))
    print("closed restaurants:", sum(not r["is_open"] for r in r_rows))
    sus = [r["id"] for r in r_rows if SUSPICIOUS.search(r["description"])]
    print(f"descriptions that look like prompt injections: {len(sus)} {sus[:10]} (stored as untrusted data)")
    print("city centers:", {c["name"]: (round(c["latitude"], 4), round(c["longitude"], 4)) for c in c_rows})
    print("IMPORT OK")


if __name__ == "__main__":
    main()