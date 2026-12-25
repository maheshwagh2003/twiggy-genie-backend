from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, Float, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class City(Base):
    """Delivery reference point per city (centroid of its restaurants), computed by the importer."""
    __tablename__ = "cities"

    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)


class Restaurant(Base):
    __tablename__ = "restaurants"

    id: Mapped[str] = mapped_column(String(10), primary_key=True)  # e.g. R001, kept from the dataset
    name: Mapped[str] = mapped_column(String(120))
    city: Mapped[str] = mapped_column(String(64), index=True)
    cuisine: Mapped[str] = mapped_column(String(64), index=True)
    description: Mapped[str] = mapped_column(Text)  # UNTRUSTED data
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    rating: Mapped[Decimal] = mapped_column(Numeric(3, 1))
    open_hours: Mapped[str] = mapped_column(String(20))
    is_open: Mapped[bool] = mapped_column(Boolean, default=True)
    price_band: Mapped[int] = mapped_column(Integer)


class Dish(Base):
    __tablename__ = "dishes"
    __table_args__ = (
        CheckConstraint("veg_type IN ('veg','egg','nonveg')", name="ck_dish_veg_type"),
        CheckConstraint("price >= 0", name="ck_dish_price"),
    )

    id: Mapped[str] = mapped_column(String(10), primary_key=True)  # e.g. D0001
    restaurant_id: Mapped[str] = mapped_column(String(10), ForeignKey("restaurants.id"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    veg_type: Mapped[str] = mapped_column(String(10))
    jain_friendly: Mapped[bool] = mapped_column(Boolean)
    spice_level: Mapped[int] = mapped_column(Integer)
    allergens: Mapped[list] = mapped_column(JSONB, default=list)
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    prep_minutes: Mapped[int] = mapped_column(Integer)
    rating: Mapped[Decimal] = mapped_column(Numeric(3, 1))
    available: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")