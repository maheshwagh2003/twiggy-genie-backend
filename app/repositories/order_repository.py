import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import Order, OrderConfirmation, OrderItem, OrderStatusHistory


def get_confirmation_for_update(db: Session, token_hash: str) -> OrderConfirmation | None:
    return db.scalar(select(OrderConfirmation).where(OrderConfirmation.token_hash == token_hash).with_for_update())


def expire_open_confirmations(db: Session, cart_id: uuid.UUID, now: datetime) -> None:
    db.execute(update(OrderConfirmation)
               .where(OrderConfirmation.cart_id == cart_id, OrderConfirmation.used_at.is_(None),
                      OrderConfirmation.expires_at > now)
               .values(expires_at=now))


def get_order(db: Session, order_id: uuid.UUID, user_id: uuid.UUID) -> Order | None:
    return db.scalar(select(Order).where(Order.id == order_id, Order.user_id == user_id))


def list_orders(db: Session, user_id: uuid.UUID, limit: int = 50) -> list[Order]:
    return list(db.scalars(select(Order).where(Order.user_id == user_id)
                           .order_by(Order.created_at.desc()).limit(limit)))


def get_items(db: Session, order_id: uuid.UUID) -> list[OrderItem]:
    return list(db.scalars(select(OrderItem).where(OrderItem.order_id == order_id).order_by(OrderItem.dish_name_snapshot)))


def get_history(db: Session, order_id: uuid.UUID) -> list[OrderStatusHistory]:
    return list(db.scalars(select(OrderStatusHistory).where(OrderStatusHistory.order_id == order_id)
                           .order_by(OrderStatusHistory.occurred_at)))
    
def recent_lines(db: Session, user_id: uuid.UUID, limit: int = 300):
    """(order_id, restaurant_id, created_at, dish_id, dish_name, quantity) for non-cancelled orders, newest first."""
    stmt = (select(Order.id, Order.restaurant_id, Order.created_at, OrderItem.dish_id,
                   OrderItem.dish_name_snapshot, OrderItem.quantity)
            .join(OrderItem, OrderItem.order_id == Order.id)
            .where(Order.user_id == user_id, Order.status != "CANCELLED")
            .order_by(Order.created_at.desc()).limit(limit))
    return db.execute(stmt).all()