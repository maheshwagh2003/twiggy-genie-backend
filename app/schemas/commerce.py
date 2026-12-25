import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import Money


class AddCartItemRequest(BaseModel):
    dish_id: str = Field(min_length=1, max_length=10)
    quantity: int = Field(default=1, ge=1, le=20)


class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(ge=1, le=20)


class PlaceOrderRequest(BaseModel):
    confirmation_id: str = Field(min_length=10, max_length=200)
    confirm_high_value: bool = False


class RestaurantSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    city: str
    cuisine: str
    rating: Money
    open_hours: str
    is_open: bool
    price_band: int
    latitude: float
    longitude: float


class RestaurantDetail(RestaurantSummary):
    description: str  # UNTRUSTED text: UI only, never shown to the LLM as instructions


class RestaurantSearchItem(RestaurantSummary):
    eligible_dish_count: int
    min_eligible_price: Money
    estimated_eta_minutes: int


class RestaurantSearchResult(BaseModel):
    count: int
    restaurants: list[RestaurantSearchItem]
    applied_filters: dict


class DishOut(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: Money
    prep_minutes: int
    rating: Money
    available: bool
    suitable: bool = True
    blocked_reasons: list[str] = Field(default_factory=list)


class MenuOut(BaseModel):
    restaurant: RestaurantSummary
    dishes: list[DishOut]
    hidden_unsuitable_count: int


class CartItemOut(BaseModel):
    id: uuid.UUID
    dish_id: str
    name: str
    quantity: int
    unit_price: Money
    line_total: Money


class CartOut(BaseModel):
    cart_id: uuid.UUID | None
    restaurant: RestaurantSummary | None
    items: list[CartItemOut]
    item_count: int
    subtotal: Money
    delivery_fee: Money
    total: Money
    version: int
    budget: Money | None
    requires_high_value_confirmation: bool
    warnings: list[str] = Field(default_factory=list)


class PreviewOut(BaseModel):
    restaurant: RestaurantSummary
    items: list[CartItemOut]
    subtotal: Money
    delivery_fee: Money
    total: Money
    eta_minutes: int
    confirmation_id: str
    confirmation_expires_at: datetime
    requires_high_value_confirmation: bool
    cart_version: int
    warnings: list[str] = Field(default_factory=list)


class OrderItemOut(BaseModel):
    dish_id: str
    dish_name: str
    unit_price: Money
    quantity: int
    line_total: Money


class OrderOut(BaseModel):
    id: uuid.UUID
    status: str
    restaurant_id: str
    restaurant_name: str
    items: list[OrderItemOut]
    subtotal: Money
    delivery_fee: Money
    total: Money
    eta_minutes: int
    created_at: datetime


class StatusEvent(BaseModel):
    status: str
    occurred_at: datetime


class TrackOut(BaseModel):
    order_id: uuid.UUID
    status: str
    restaurant_name: str
    eta_minutes: int
    placed_at: datetime
    estimated_delivery_at: datetime
    remaining_minutes: int | None
    cancellable: bool
    history: list[StatusEvent]