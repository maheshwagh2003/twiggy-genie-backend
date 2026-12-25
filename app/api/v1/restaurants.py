from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.database.connection import get_db
from app.models import User
from app.schemas.commerce import RestaurantDetail, RestaurantSearchResult
from app.schemas.common import Diet
from app.services import catalog_service

router = APIRouter(tags=["restaurants"])


@router.get("/restaurants", response_model=RestaurantSearchResult)
def list_restaurants(
    city: str | None = Query(None, max_length=64),
    cuisine: str | None = Query(None, max_length=64),
    diet: Diet | None = None,
    max_price: Decimal | None = Query(None, gt=0),
    max_eta: int | None = Query(None, gt=0),
    min_rating: float | None = Query(None, ge=0, le=5),
    only_open: bool = True,
    limit: int = Query(10, ge=1, le=50),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    query: str | None = Query(None, max_length=64),
):
    return catalog_service.search_restaurants(
        db, user.id, city=city, cuisine=cuisine,query=query, diet=diet.value if diet else None, max_price=max_price,
        max_eta=max_eta, min_rating=min_rating, only_open=only_open, limit=limit)


@router.get("/restaurants/{restaurant_id}", response_model=RestaurantDetail)
def get_restaurant(restaurant_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return catalog_service.get_restaurant(db, restaurant_id)