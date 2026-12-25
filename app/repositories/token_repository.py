from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import McpToken, RefreshToken


def get_refresh_for_update(db: Session, token_hash: str) -> RefreshToken | None:
    return db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash).with_for_update())


def revoke_refresh_family(db: Session, family_id, now: datetime) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )


def get_mcp_by_hash(db: Session, token_hash: str) -> McpToken | None:
    return db.scalar(select(McpToken).where(McpToken.token_hash == token_hash))