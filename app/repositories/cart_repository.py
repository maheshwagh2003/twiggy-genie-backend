import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Cart, CartItem


def get_active_cart(db: Session, user_id: uuid.UUID, lock: bool = False) -> Cart | None:
    stmt = select(Cart).where(Cart.user_id == user_id, Cart.status == "ACTIVE")
    if lock:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def get_cart_for_update(db: Session, cart_id: uuid.UUID) -> Cart | None:
    return db.scalar(select(Cart).where(Cart.id == cart_id).with_for_update())


def get_or_create_active_cart(db: Session, user_id: uuid.UUID) -> Cart:
    cart = get_active_cart(db, user_id, lock=True)
    if cart:
        return cart
    try:
        with db.begin_nested():  # savepoint: a racing creator trips the partial unique index
            cart = Cart(user_id=user_id)
            db.add(cart)
    except IntegrityError:
        cart = get_active_cart(db, user_id, lock=True)
    return cart


def get_items(db: Session, cart_id: uuid.UUID) -> list[CartItem]:
    return list(db.scalars(select(CartItem).where(CartItem.cart_id == cart_id)
                           .order_by(CartItem.created_at, CartItem.id)))