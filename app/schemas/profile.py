from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import AllergenList, CityField, Diet, DietField, Money


class ProfileIn(BaseModel):
    diet: DietField
    allergens: AllergenList = Field(default_factory=list)
    city: CityField | None = Field(default=None, min_length=1, max_length=64)
    default_budget: Decimal | None = Field(default=None, gt=0, le=1_000_000)
    address: str | None = Field(default=None, max_length=500)


class ProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    diet: Diet
    allergens: list[str]
    city: str | None
    default_budget: Money | None
    address: str | None