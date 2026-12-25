import uuid
from datetime import timedelta
from decimal import Decimal

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import AppError, ConflictError, NotFoundError, PolicyViolation
from app.core.security import generate_opaque_token, hash_token, utcnow
from app.domain.calculators.pricing import compute_totals
from app.domain.policies import budget_policy
from app.domain.policies.evaluate import evaluate_orderable
from app.models import Order, OrderConfirmation, OrderItem, OrderStatusHistory
from app.repositories import cart_repository as carts
from app.repositories import catalog_repository as catalog
from app.repositories import order_repository as orders
from app.schemas.commerce import (CartItemOut, OrderItemOut, OrderOut, PreviewOut, RestaurantSummary,
                                  StatusEvent, TrackOut)
from app.services import catalog_service, cart_service, profile_service
from app.simulator import order_simulator as sim

settings = get_settings()
ZERO = Decimal("0.00")


# ---------- shared validation ----------
def _validate_lines(profile, restaurant, items, dishes) -> None:
    for i in items:
        v = evaluate_orderable(diet=profile.diet, allergens=profile.allergens,
                               dish=dishes[i.dish_id], restaurant=restaurant)
        if v:
            raise PolicyViolation(v[0])


def _eta(db, profile, restaurant, items, dishes) -> int:
    return catalog_service.eta_for(db, profile.city, restaurant, [dishes[i.dish_id].prep_minutes for i in items])


# ---------- preview ----------
def preview_order(db: Session, user_id: uuid.UUID) -> PreviewOut:
    profile = profile_service.get_profile(db, user_id)
    cart = carts.get_active_cart(db, user_id, lock=True)
    items = carts.get_items(db, cart.id) if cart else []
    if not items:
        raise ConflictError("Your cart is empty", code="cart_empty")
    dishes = catalog.get_dishes(db, [i.dish_id for i in items])
    warnings: list[str] = []
    if cart_service.sync_prices(cart, items, dishes):
        warnings.append("Some prices changed and were updated to the current menu prices.")
    restaurant = catalog.get_restaurant(db, cart.restaurant_id)
    _validate_lines(profile, restaurant, items, dishes)

    totals = compute_totals(sum((i.unit_price * i.quantity for i in items), ZERO), settings.delivery_fee)
    v = budget_policy.check_budget(totals.total, profile.default_budget)
    if v:
        raise PolicyViolation(v)
    eta = _eta(db, profile, restaurant, items, dishes)
    if profile.city and profile.city.lower() != restaurant.city.lower():
        warnings.append(f"Restaurant is in {restaurant.city}, not {profile.city}; ETA is approximate.")

    now = utcnow()
    orders.expire_open_confirmations(db, cart.id, now)  # only the newest preview is usable
    raw = generate_opaque_token()
    db.add(OrderConfirmation(cart_id=cart.id, cart_version=cart.version, user_id=user_id,
                             token_hash=hash_token(raw),
                             expires_at=now + timedelta(seconds=settings.confirmation_expiry_seconds)))
    out = PreviewOut(
        restaurant=RestaurantSummary.model_validate(restaurant),
        items=[CartItemOut(id=i.id, dish_id=i.dish_id, name=dishes[i.dish_id].name, quantity=i.quantity,
                           unit_price=i.unit_price, line_total=i.unit_price * i.quantity) for i in items],
        subtotal=totals.subtotal, delivery_fee=totals.delivery_fee, total=totals.total, eta_minutes=eta,
        confirmation_id=raw, confirmation_expires_at=now + timedelta(seconds=settings.confirmation_expiry_seconds),
        requires_high_value_confirmation=budget_policy.requires_high_value_confirmation(totals.total),
        cart_version=cart.version, warnings=warnings)
    db.commit()
    return out


# ---------- place ----------
def place_order(db: Session, user_id: uuid.UUID, confirmation_id: str, confirm_high_value: bool = False) -> OrderOut:
    conf = orders.get_confirmation_for_update(db, hash_token(confirmation_id))
    # unknown id and someone else's id are deliberately indistinguishable
    if conf is None or conf.user_id != user_id:
        raise AppError("Invalid confirmation ID. Preview the order first.", code="invalid_confirmation", status_code=400)
    if conf.used_at is not None:
        raise ConflictError("This confirmation was already used", code="confirmation_used")
    now = utcnow()
    if conf.expires_at <= now:
        raise ConflictError("This confirmation expired or was replaced. Preview the order again.",
                            code="confirmation_expired")

    cart = carts.get_cart_for_update(db, conf.cart_id)
    if cart is None or cart.status != "ACTIVE" or cart.version != conf.cart_version:
        raise ConflictError("The cart changed after the preview. Preview the order again.", code="confirmation_stale")

    profile = profile_service.get_profile(db, user_id)
    items = carts.get_items(db, cart.id)
    if not items:
        raise ConflictError("Your cart is empty", code="cart_empty")
    dishes = catalog.get_dishes(db, [i.dish_id for i in items])
    restaurant = catalog.get_restaurant(db, cart.restaurant_id)

    # FRESH checks at placement time
    _validate_lines(profile, restaurant, items, dishes)
    if any(i.unit_price != dishes[i.dish_id].price for i in items):
        raise ConflictError("Prices changed since the preview. Review your cart and preview again.", code="price_changed")
    totals = compute_totals(sum((i.unit_price * i.quantity for i in items), ZERO), settings.delivery_fee)
    v = budget_policy.check_budget(totals.total, profile.default_budget)
    if v:
        raise PolicyViolation(v)
    if budget_policy.requires_high_value_confirmation(totals.total) and not confirm_high_value:
        raise ConflictError(f"Orders above ₹2000 need an extra explicit confirmation (total ₹{totals.total}).",
                            code="high_value_confirmation_required")

    order = Order(user_id=user_id, restaurant_id=restaurant.id, confirmation_id=conf.id, status="PLACED",
                  subtotal=totals.subtotal, delivery_fee=totals.delivery_fee, total=totals.total,
                  eta_minutes=_eta(db, profile, restaurant, items, dishes), created_at=now)
    db.add(order)
    try:
        db.flush()  # orders.confirmation_id is UNIQUE: the DB itself forbids a second order per confirmation
    except IntegrityError:
        db.rollback()
        raise ConflictError("This confirmation was already used", code="confirmation_used")
    for i in items:
        db.add(OrderItem(order_id=order.id, dish_id=i.dish_id, dish_name_snapshot=dishes[i.dish_id].name,
                         unit_price=i.unit_price, quantity=i.quantity))
    db.add(OrderStatusHistory(order_id=order.id, status="PLACED", occurred_at=now))
    conf.used_at = now
    cart.status = "CHECKED_OUT"
    cart.version += 1
    db.commit()
    return _order_out(db, order)


# ---------- read / track ----------
def _sync_status(db: Session, order: Order) -> None:
    """Derive the status from elapsed time and lazily persist history. Row-locked so cancel can't race it."""
    db.refresh(order, with_for_update=True)
    if order.status in sim.TERMINAL:
        return
    reached = sim.reached_stages(order.created_at, order.eta_minutes, utcnow(),
                                 enabled=settings.order_simulator_enabled, speed=settings.simulator_speed)
    db.execute(pg_insert(OrderStatusHistory).values(
        [{"id": uuid.uuid4(), "order_id": order.id, "status": s, "occurred_at": t} for s, t in reached]
    ).on_conflict_do_nothing(constraint="uq_order_status"))
    order.status = reached[-1][0]


def _get_owned(db, user_id, order_id) -> Order:
    order = orders.get_order(db, order_id, user_id)
    if order is None:
        raise NotFoundError("Order not found", code="order_not_found")
    return order


def _order_out(db: Session, order: Order) -> OrderOut:
    restaurant = catalog.get_restaurant(db, order.restaurant_id)
    items = orders.get_items(db, order.id)
    return OrderOut(
        id=order.id, status=order.status, restaurant_id=order.restaurant_id, restaurant_name=restaurant.name,
        items=[OrderItemOut(dish_id=i.dish_id, dish_name=i.dish_name_snapshot, unit_price=i.unit_price,
                            quantity=i.quantity, line_total=i.unit_price * i.quantity) for i in items],
        subtotal=order.subtotal, delivery_fee=order.delivery_fee, total=order.total,
        eta_minutes=order.eta_minutes, created_at=order.created_at)


def get_order(db: Session, user_id, order_id) -> OrderOut:
    order = _get_owned(db, user_id, order_id)
    _sync_status(db, order)
    db.commit()
    return _order_out(db, order)


def list_orders(db: Session, user_id) -> list[OrderOut]:
    result = []
    for o in orders.list_orders(db, user_id):
        _sync_status(db, o)
        result.append(o)
    db.commit()
    return [_order_out(db, o) for o in result]


def track_order(db: Session, user_id, order_id) -> TrackOut:
    order = _get_owned(db, user_id, order_id)
    _sync_status(db, order)
    db.commit()
    restaurant = catalog.get_restaurant(db, order.restaurant_id)
    
    print(f"[DEBUG] RESTAURANT:: {restaurant}")
    est = order.created_at + sim.window(order.eta_minutes, settings.simulator_speed)
    remaining = None
    if order.status == "DELIVERED":
        remaining = 0
    elif order.status != "CANCELLED":
        remaining = max(0, int(-(-(est - utcnow()).total_seconds() // 60)))
    return TrackOut(
        order_id=order.id, status=order.status, restaurant_name=restaurant.name, eta_minutes=order.eta_minutes,
        placed_at=order.created_at, estimated_delivery_at=est, remaining_minutes=remaining,
        cancellable=order.status in sim.CANCELLABLE,
        history=[StatusEvent(status=h.status, occurred_at=h.occurred_at) for h in orders.get_history(db, order.id)])


def cancel_order(db: Session, user_id, order_id) -> OrderOut:
    order = _get_owned(db, user_id, order_id)
    _sync_status(db, order)  # locks the row and brings the status up to date
    if order.status == "CANCELLED":
        raise ConflictError("Order is already cancelled", code="already_cancelled")
    if order.status not in sim.CANCELLABLE:
        raise ConflictError(f"Order can no longer be cancelled (status: {order.status})", code="not_cancellable")
    now = utcnow()
    order.status = "CANCELLED"
    order.cancelled_at = now
    db.add(OrderStatusHistory(order_id=order.id, status="CANCELLED", occurred_at=now))
    db.commit()
    return _order_out(db, order)

def latest_order_id(db: Session, user_id: uuid.UUID) -> uuid.UUID:
    recent = orders.list_orders(db, user_id, limit=1)
    if not recent:
        raise NotFoundError("You have no orders yet", code="order_not_found")
    return recent[0].id

def usual_summary(db: Session, user_id: uuid.UUID, max_restaurants: int = 3, max_dishes: int = 4) -> list[dict]:
    """G2 preference memory: the user's most-ordered restaurants and dishes, from real past orders."""
    rows = orders.recent_lines(db, user_id)
    per: dict[str, dict] = {}
    for oid, rid, created, did, name, qty in rows:        # newest first, so the first quantity seen is the latest
        r = per.setdefault(rid, {"orders": set(), "last": created, "dishes": {}})
        r["orders"].add(oid)
        d = r["dishes"].setdefault(did, {"name": name, "orders": set(), "quantity": qty})
        d["orders"].add(oid)
    ranked = sorted(per.items(), key=lambda kv: (-len(kv[1]["orders"]), -kv[1]["last"].timestamp()))[:max_restaurants]
    out = []
    for rid, r in ranked:
        restaurant = catalog.get_restaurant(db, rid)
        top = sorted(r["dishes"].items(), key=lambda kv: -len(kv[1]["orders"]))[:max_dishes]
        out.append({"restaurant_id": rid, "restaurant_name": restaurant.name if restaurant else rid,
                    "orders": len(r["orders"]),
                    "dishes": [{"dish_id": did, "name": d["name"], "quantity": d["quantity"]} for did, d in top]})
    return out  