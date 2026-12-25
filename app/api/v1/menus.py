from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.database.connection import get_db
from app.models import User
from app.schemas.commerce import DishOut, MenuOut
from app.services import catalog_service

router = APIRouter(tags=["menus"])


@router.get("/restaurants/{restaurant_id}/menu", response_model=MenuOut)
def get_menu(restaurant_id: str, include_unsuitable: bool = False,
             max_price: Decimal | None = Query(None, gt=0), max_spice: int | None = Query(None, ge=0, le=5),
             user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return catalog_service.get_menu(db, user.id, restaurant_id, include_unsuitable=include_unsuitable,
                                    max_price=max_price, max_spice=max_spice)


@router.get("/dishes/{dish_id}", response_model=DishOut)
def get_dish(dish_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return catalog_service.get_dish(db, user.id, dish_id)