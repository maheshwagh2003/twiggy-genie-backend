import uuid

from sqlalchemy.orm import Session

from app.models import User, UserProfile
from app.schemas.eval import EvalTokenRequest
from app.services import auth_service


def create_eval_user_token(db: Session, data: EvalTokenRequest) -> str:
    """Fresh user + profile + MCP token in ONE transaction. Never reuses a previous user."""
    user = User(
        email=f"eval-{uuid.uuid4().hex}@eval.twiggy.invalid",
        password_hash="!eval-user-no-password-login",
        is_eval=True,
    )
    db.add(user)
    db.flush()
    db.add(UserProfile(
        user_id=user.id, city=data.city, diet=data.diet.value,
        allergens=data.allergens, default_budget=data.budget,
    ))
    raw = auth_service.create_mcp_token(db, user.id)
    db.commit()
    return raw