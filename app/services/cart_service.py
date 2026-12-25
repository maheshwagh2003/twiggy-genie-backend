import uuid
from decimal import Decimal

from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import AppError, ConflictError, NotFoundError, PolicyViolation
from app.domain.policies import budget_policy
from app.domain.policies.evaluate import evaluate_orderable
from app.domain.calculators.pricing import compute_totals
from app.models import CartItem
from app.repositories import cart_repository as carts
from app.repositories import catalog_repository as catalog
from app.schemas.commerce import CartItemOut, CartOut, RestaurantSummary
from app.services import profile_service

settings = get_settings()
MAX_QTY = 20
ZERO = Decimal("0.00")


def sync_prices(cart, items, dishes) -> bool:
    """Cart prices follow the live menu. Any change bumps the version (invalidating open confirmations)."""
    changed = False
    for i in items:
        current = dishes[i.dish_id].price
        if i.unit_price != current:
            i.unit_price = current
            changed = True
    if changed:
        cart.version += 1
    return changed


def _empty(profile, cart=None) -> CartOut:
    return CartOut(cart_id=cart.id if cart else None, restaurant=None, items=[], item_count=0,
                   subtotal=ZERO, delivery_fee=ZERO, total=ZERO, version=cart.version if cart else 0,
                   budget=profile.default_budget, requires_high_value_confirmation=False)


def _build_view(db: Session, cart, profile, *, sync: bool) -> CartOut:
    items = carts.get_items(db, cart.id)
    if not items:
        return _empty(profile, cart)
    dishes = catalog.get_dishes(db, [i.dish_id for i in items])
    warnings: list[str] = []
    if sync and sync_prices(cart, items, dishes):
        warnings.append("Some prices changed and were updated to the current menu prices.")
    restaurant = catalog.get_restaurant(db, cart.restaurant_id)
    out_items = []
    for i in items:
        d = dishes[i.dish_id]
        v = evaluate_orderable(diet=profile.diet, allergens=profile.allergens, dish=d, restaurant=restaurant)
        if v:
            warnings.append(f"{d.name}: {v[0].message}")
        out_items.append(CartItemOut(id=i.id, dish_id=i.dish_id, name=d.name, quantity=i.quantity,
                                     unit_price=i.unit_price, line_total=i.unit_price * i.quantity))
    totals = compute_totals(sum((i.unit_price * i.quantity for i in items), ZERO), settings.delivery_fee)
    return CartOut(cart_id=cart.id, restaurant=RestaurantSummary.model_validate(restaurant), items=out_items,
                   item_count=sum(i.quantity for i in items), subtotal=totals.subtotal,
                   delivery_fee=totals.delivery_fee, total=totals.total, version=cart.version,
                   budget=profile.default_budget,
                   requires_high_value_confirmation=budget_policy.requires_high_value_confirmation(totals.total),
                   warnings=warnings)


def _check_budget(profile, subtotal: Decimal) -> None:
    v = budget_policy.check_budget(compute_totals(subtotal, settings.delivery_fee).total, profile.default_budget)
    if v:
        raise PolicyViolation(v)


def _validate_dish(profile, dish, restaurant) -> None:
    violations = evaluate_orderable(diet=profile.diet, allergens=profile.allergens, dish=dish, restaurant=restaurant)
    if violations:
        raise PolicyViolation(violations[0])


def view_cart(db: Session, user_id: uuid.UUID) -> CartOut:
    profile = profile_service.get_profile(db, user_id)
    cart = carts.get_active_cart(db, user_id, lock=True)
    if cart is None:
        return _empty(profile)
    view = _build_view(db, cart, profile, sync=True)
    db.commit()
    return view


def add_item(db: Session, user_id: uuid.UUID, dish_id: str, quantity: int) -> CartOut:
    profile = profile_service.get_profile(db, user_id)
    dish = catalog.get_dish(db, dish_id)
    if dish is None:
        raise NotFoundError("Dish not found", code="dish_not_found")
    restaurant = catalog.get_restaurant(db, dish.restaurant_id)
    _validate_dish(profile, dish, restaurant)

    cart = carts.get_or_create_active_cart(db, user_id)
    items = carts.get_items(db, cart.id)
    if items and cart.restaurant_id != dish.restaurant_id:
        raise ConflictError("Your cart has items from another restaurant. Clear it first to order from here.",
                            code="restaurant_mismatch")
    existing = next((i for i in items if i.dish_id == dish.id), None)
    new_qty = (existing.quantity if existing else 0) + quantity
    if new_qty > MAX_QTY:
        raise AppError(f"At most {MAX_QTY} of one dish per order", code="quantity_limit", status_code=422)

    other = sum((i.unit_price * i.quantity for i in items if i.dish_id != dish.id), ZERO)
    _check_budget(profile, other + dish.price * new_qty)

    if existing:
        existing.quantity = new_qty
        existing.unit_price = dish.price
    else:
        db.add(CartItem(cart_id=cart.id, dish_id=dish.id, quantity=quantity, unit_price=dish.price))
    cart.restaurant_id = dish.restaurant_id
    cart.version += 1
    db.flush()
    view = _build_view(db, cart, profile, sync=False)
    db.commit()
    return view


def _find_item(db, cart, item_id):
    item = next((i for i in carts.get_items(db, cart.id) if i.id == item_id), None) if cart else None
    if item is None:
        raise NotFoundError("Cart item not found", code="cart_item_not_found")
    return item


def update_item(db: Session, user_id: uuid.UUID, item_id: uuid.UUID, quantity: int) -> CartOut:
    profile = profile_service.get_profile(db, user_id)
    cart = carts.get_active_cart(db, user_id, lock=True)
    item = _find_item(db, cart, item_id)
    if quantity > item.quantity:  # only increases can newly violate a rule
        dish = catalog.get_dish(db, item.dish_id)
        _validate_dish(profile, dish, catalog.get_restaurant(db, dish.restaurant_id))
        others = sum((i.unit_price * i.quantity for i in carts.get_items(db, cart.id) if i.id != item.id), ZERO)
        _check_budget(profile, others + dish.price * quantity)
        item.unit_price = dish.price
    item.quantity = quantity
    cart.version += 1
    db.flush()
    view = _build_view(db, cart, profile, sync=False)
    db.commit()
    return view


def remove_item(db: Session, user_id: uuid.UUID, item_id: uuid.UUID) -> CartOut:
    profile = profile_service.get_profile(db, user_id)
    cart = carts.get_active_cart(db, user_id, lock=True)
    item = _find_item(db, cart, item_id)
    db.delete(item)
    db.flush()
    if not carts.get_items(db, cart.id):
        cart.restaurant_id = None
    cart.version += 1
    view = _build_view(db, cart, profile, sync=False)
    db.commit()
    return view


def clear_cart(db: Session, user_id: uuid.UUID) -> CartOut:
    profile = profile_service.get_profile(db, user_id)
    cart = carts.get_active_cart(db, user_id, lock=True)
    if cart is None:
        return _empty(profile)
    for i in carts.get_items(db, cart.id):
        db.delete(i)
    cart.restaurant_id = None
    cart.version += 1
    db.flush()
    view = _build_view(db, cart, profile, sync=False)
    db.commit()
    return view