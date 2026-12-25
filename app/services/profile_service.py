import uuid

from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.models import UserProfile
from app.repositories import user_repository as users
from app.schemas.profile import ProfileIn


def get_profile(db: Session, user_id: uuid.UUID) -> UserProfile:
    profile = users.get_profile(db, user_id)
    if profile is None:
        raise NotFoundError("Profile not found")
    return profile


def update_profile(db: Session, user_id: uuid.UUID, data: ProfileIn) -> UserProfile:
    profile = get_profile(db, user_id)
    profile.diet = data.diet.value
    profile.allergens = data.allergens
    profile.city = data.city
    profile.default_budget = data.default_budget
    profile.address = data.address
    db.commit()
    return profile