from collections import defaultdict
from decimal import Decimal

from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import NotFoundError
from app.domain.calculators.eta_calculator import DEFAULT_DISTANCE_KM, estimate_eta, haversine_km
# from app.domain.policies.allergen_policy import normalize_allergen
from app.domain.policies.diet_policy import stricter_diet
from app.domain.policies.evaluate import evaluate_suitability
from app.repositories import catalog_repository as repo
from app.schemas.commerce import (DishOut, MenuOut, RestaurantDetail, RestaurantSearchItem,
                                  RestaurantSearchResult, RestaurantSummary)
from app.services import profile_service

from app.domain.allergens import canonicalize_many
from app.schemas.common import canonical_city

settings = get_settings()


def delivery_distance_km(centers: dict, delivery_city: str | None, restaurant) -> float:
    """Delivery point = centre of the user's city if it matches the restaurant's city, else of the restaurant's city."""
    same = delivery_city and delivery_city.lower() == restaurant.city.lower()
    point = centers.get(delivery_city.lower()) if same else centers.get(restaurant.city.lower())
    if point is None:
        return DEFAULT_DISTANCE_KM
    return haversine_km(restaurant.latitude, restaurant.longitude, point[0], point[1])


def eta_for(db: Session, delivery_city: str | None, restaurant, prep_minutes: list[int]) -> int:
    km = delivery_distance_km(repo.get_city_centers(db), delivery_city, restaurant)
    return estimate_eta(prep_minutes, km, settings.travel_speed_kmph, settings.handling_minutes)


def dish_out(dish, diet: str, allergens) -> DishOut:
    violations = evaluate_suitability(diet=diet, allergens=allergens, dish=dish)
    return DishOut(
        id=dish.id, restaurant_id=dish.restaurant_id, name=dish.name, veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly, spice_level=dish.spice_level,
        allergens=list(dish.allergens) if isinstance(dish.allergens, list) else [],
        price=dish.price, prep_minutes=dish.prep_minutes, rating=dish.rating, available=dish.available,
        suitable=not violations, blocked_reasons=[v.message for v in violations])

def search_restaurants(db: Session, user_id, *, city: str | None = None, cuisine: str | None = None,
                       query: str | None = None, diet: str | None = None,
                       exclude_allergens: list[str] | None = None, max_price: Decimal | None = None,
                       max_eta: int | None = None, min_rating: float | None = None,
                       only_open: bool = True, limit: int = 10) -> RestaurantSearchResult:
    profile = profile_service.get_profile(db, user_id)
    eff_diet = stricter_diet(profile.diet, diet)
    allergens = sorted(set(canonicalize_many([*(profile.allergens or []), *(exclude_allergens or [])])))
    target_city = canonical_city(city) if city else profile.city
    q = (query or "").strip().lower() or None

    restaurants = repo.list_restaurants(db, city=target_city, cuisine=cuisine,
                                        min_rating=min_rating, only_open=only_open)
    by_rest = defaultdict(list)
    for d in repo.dishes_for_restaurants(db, [r.id for r in restaurants]):
        by_rest[d.restaurant_id].append(d)
    centers = repo.get_city_centers(db)

    found: list[RestaurantSearchItem] = []
    for r in restaurants:
        eligible = [d for d in by_rest[r.id]
                    if d.available and not evaluate_suitability(diet=eff_diet, allergens=allergens, dish=d)]
        if max_price is not None:
            eligible = [d for d in eligible if d.price <= max_price]
        if not eligible:
            continue
        if q and not (q in r.name.lower() or q in r.cuisine.lower() or any(q in d.name.lower() for d in eligible)):
            continue
        eta = estimate_eta([min(d.prep_minutes for d in eligible)],
                           delivery_distance_km(centers, target_city, r),
                           settings.travel_speed_kmph, settings.handling_minutes)
        if max_eta is not None and eta > max_eta:
            continue
        found.append(RestaurantSearchItem.model_validate({
            **RestaurantSummary.model_validate(r).model_dump(),
            "eligible_dish_count": len(eligible),
            "min_eligible_price": min(d.price for d in eligible),
            "estimated_eta_minutes": eta}))
    return RestaurantSearchResult(
        count=len(found), restaurants=found[:limit],
        applied_filters={"city": target_city, "cuisine": cuisine, "query": query, "diet": eff_diet,
                         "allergens": allergens,
                         "max_price": float(max_price) if max_price is not None else None,
                         "max_eta": max_eta, "min_rating": min_rating, "only_open": only_open})



def get_restaurant(db: Session, restaurant_id: str) -> RestaurantDetail:
    r = repo.get_restaurant(db, restaurant_id)
    if r is None:
        raise NotFoundError("Restaurant not found", code="restaurant_not_found")
    return RestaurantDetail.model_validate(r)


def get_menu(db: Session, user_id, restaurant_id: str, *, include_unsuitable: bool = False,
             max_price: Decimal | None = None, max_spice: int | None = None) -> MenuOut:
    r = repo.get_restaurant(db, restaurant_id)
    if r is None:
        raise NotFoundError("Restaurant not found", code="restaurant_not_found")
    profile = profile_service.get_profile(db, user_id)
    out, hidden = [], 0
    for d in repo.dishes_for_restaurants(db, [r.id]):
        if max_price is not None and d.price > max_price:
            continue
        if max_spice is not None and d.spice_level > max_spice:
            continue
        dto = dish_out(d, profile.diet, profile.allergens)
        if not dto.suitable and not include_unsuitable:
            hidden += 1
            continue
        out.append(dto)
    return MenuOut(restaurant=RestaurantSummary.model_validate(r), dishes=out, hidden_unsuitable_count=hidden)


def get_dish(db: Session, user_id, dish_id: str) -> DishOut:
    d = repo.get_dish(db, dish_id)
    if d is None:
        raise NotFoundError("Dish not found", code="dish_not_found")
    profile = profile_service.get_profile(db, user_id)
    return dish_out(d, profile.diet, profile.allergens)