import uuid
from datetime import timedelta

from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import ConflictError, UnauthorizedError
from app.core.security import (burn_password_check, create_access_token, generate_opaque_token,
                               hash_password, hash_token, utcnow, verify_password)
from app.models import McpToken, RefreshToken, User, UserProfile
from app.repositories import token_repository as tokens
from app.repositories import user_repository as users
from app.schemas.auth import SignupRequest, TokenPair

settings = get_settings()


def _issue_pair(db: Session, user_id: uuid.UUID, family_id: uuid.UUID | None = None) -> TokenPair:
    raw_refresh = generate_opaque_token()
    db.add(RefreshToken(
        user_id=user_id,
        family_id=family_id or uuid.uuid4(),
        token_hash=hash_token(raw_refresh),
        expires_at=utcnow() + timedelta(days=settings.refresh_token_expire_days),
    ))
    return TokenPair(
        access_token=create_access_token(user_id),
        refresh_token=raw_refresh,
        expires_in=settings.access_token_expire_minutes * 60,
    )


def signup(db: Session, data: SignupRequest) -> TokenPair:
    email = data.email.lower()
    if users.get_by_email(db, email):
        raise ConflictError("Email already registered", code="email_taken")
    user = User(email=email, password_hash=hash_password(data.password))
    db.add(user)
    db.flush()
    db.add(UserProfile(
        user_id=user.id, city=data.city, diet=data.diet.value, allergens=data.allergens,
        default_budget=data.default_budget, address=data.address,
    ))
    pair = _issue_pair(db, user.id)
    db.commit()
    return pair


def login(db: Session, email: str, password: str) -> TokenPair:
    user = users.get_by_email(db, email.lower())
    if user is None:
        burn_password_check(password)
        raise UnauthorizedError("Invalid email or password")
    if not verify_password(password, user.password_hash):
        raise UnauthorizedError("Invalid email or password")
    pair = _issue_pair(db, user.id)
    db.commit()
    return pair


def refresh(db: Session, raw_refresh: str) -> TokenPair:
    now = utcnow()
    rec = tokens.get_refresh_for_update(db, hash_token(raw_refresh))
    if rec is None:
        raise UnauthorizedError("Invalid refresh token")
    if rec.revoked_at is not None:
        # A rotated-out token was presented again: assume theft, kill the whole chain.
        tokens.revoke_refresh_family(db, rec.family_id, now)
        db.commit()
        raise UnauthorizedError("Refresh token reuse detected; please log in again", code="token_reuse")
    if rec.expires_at <= now:
        raise UnauthorizedError("Refresh token expired")
    rec.revoked_at = now
    pair = _issue_pair(db, rec.user_id, rec.family_id)
    db.commit()
    return pair


def logout(db: Session, raw_refresh: str) -> None:
    rec = tokens.get_refresh_for_update(db, hash_token(raw_refresh))
    if rec is not None:
        tokens.revoke_refresh_family(db, rec.family_id, utcnow())
        db.commit()


def create_mcp_token(db: Session, user_id: uuid.UUID) -> str:
    """Adds (does not commit) an MCP token row. Returns the raw token, which is never stored."""
    raw = generate_opaque_token()
    db.add(McpToken(
        user_id=user_id,
        token_hash=hash_token(raw),
        expires_at=utcnow() + timedelta(days=settings.mcp_token_expire_days),
    ))
    return raw


def resolve_mcp_token(db: Session, raw_token: str) -> User | None:
    """The one place MCP bearer tokens are verified: hash, lookup, expiry, revocation, user."""
    rec = tokens.get_mcp_by_hash(db, hash_token(raw_token))
    if rec is None or rec.revoked_at is not None or rec.expires_at <= utcnow():
        return None
    return users.get_by_id(db, rec.user_id)