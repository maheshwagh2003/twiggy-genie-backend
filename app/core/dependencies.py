import uuid

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.exceptions import UnauthorizedError
from app.core.security import decode_access_token
from app.database.connection import get_db
from app.models import User

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if creds is None:
        raise UnauthorizedError("Missing bearer token")
    sub = decode_access_token(creds.credentials)
    if not sub:
        raise UnauthorizedError("Invalid or expired token")
    try:
        user = db.get(User, uuid.UUID(sub))
    except ValueError:
        user = None
    if user is None:
        raise UnauthorizedError("User not found")
    return user