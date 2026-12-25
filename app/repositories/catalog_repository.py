from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import City, Dish, Restaurant


def get_restaurant(db: Session, restaurant_id: str) -> Restaurant | None:
    return db.get(Restaurant, restaurant_id)


def get_dish(db: Session, dish_id: str) -> Dish | None:
    return db.get(Dish, dish_id)


def get_dishes(db: Session, ids: list[str]) -> dict[str, Dish]:
    if not ids:
        return {}
    return {d.id: d for d in db.scalars(select(Dish).where(Dish.id.in_(ids)))}


def list_restaurants(db: Session, *, city: str | None, cuisine: str | None,
                     min_rating: float | None, only_open: bool) -> list[Restaurant]:
    stmt = select(Restaurant)
    if city:
        stmt = stmt.where(func.lower(Restaurant.city) == city.lower())
    if cuisine:
        stmt = stmt.where(Restaurant.cuisine.icontains(cuisine, autoescape=True))
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= Decimal(str(min_rating)))
    if only_open:
        stmt = stmt.where(Restaurant.is_open.is_(True))
    return list(db.scalars(stmt.order_by(Restaurant.rating.desc(), Restaurant.name)))


def dishes_for_restaurants(db: Session, ids: list[str]) -> list[Dish]:
    if not ids:
        return []
    return list(db.scalars(select(Dish).where(Dish.restaurant_id.in_(ids)).order_by(Dish.id)))


def get_city_centers(db: Session) -> dict[str, tuple[float, float]]:
    return {c.name.lower(): (c.latitude, c.longitude) for c in db.scalars(select(City))}