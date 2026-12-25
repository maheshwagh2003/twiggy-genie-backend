from decimal import Decimal

from pydantic import BaseModel, Field

from app.schemas.common import AllergenList, CityField, DietField, Diet


class EvalTokenRequest(BaseModel):
    diet: DietField
    allergens: AllergenList = Field(default_factory=list)
    city: CityField | None = Field(default=None, min_length=1, max_length=64)
    budget: Decimal | None = Field(default=None, gt=0, le=1_000_000)


class EvalTokenResponse(BaseModel):
    token: str