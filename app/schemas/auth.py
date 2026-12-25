from pydantic import BaseModel, EmailStr, Field, field_validator

from app.schemas.common import AllergenList, CityField, DietField, Diet, Money
from decimal import Decimal


class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)
    diet: DietField = Diet.veg
    allergens: AllergenList = Field(default_factory=list)
    city: CityField | None = Field(default=None, min_length=1, max_length=64)
    default_budget: Decimal | None = Field(default=None, gt=0, le=1_000_000)
    address: str | None = Field(default=None, max_length=500)

    @field_validator("password")
    @classmethod
    def _bcrypt_limit(cls, v: str) -> str:
        if len(v.encode("utf-8")) > 72:
            raise ValueError("password must be at most 72 bytes")
        return v


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=72)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=10, max_length=200)


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int