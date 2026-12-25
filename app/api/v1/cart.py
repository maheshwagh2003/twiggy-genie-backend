import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.database.connection import get_db
from app.models import User
from app.schemas.commerce import AddCartItemRequest, CartOut, UpdateCartItemRequest
from app.services import cart_service

router = APIRouter(prefix="/cart", tags=["cart"])


@router.post("/items", response_model=CartOut, status_code=status.HTTP_201_CREATED)
def add_item(body: AddCartItemRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return cart_service.add_item(db, user.id, body.dish_id, body.quantity)


@router.get("", response_model=CartOut)
def get_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return cart_service.view_cart(db, user.id)


@router.patch("/items/{item_id}", response_model=CartOut)
def update_item(item_id: uuid.UUID, body: UpdateCartItemRequest,
                user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return cart_service.update_item(db, user.id, item_id, body.quantity)


@router.delete("/items/{item_id}", response_model=CartOut)
def remove_item(item_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return cart_service.remove_item(db, user.id, item_id)


@router.delete("", response_model=CartOut)
def clear_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return cart_service.clear_cart(db, user.id)