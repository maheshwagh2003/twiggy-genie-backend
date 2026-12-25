import uuid
from contextvars import ContextVar

from app.core.exceptions import UnauthorizedError

_current_user_id: ContextVar[uuid.UUID | None] = ContextVar("mcp_user_id", default=None)


def set_current_user(user_id: uuid.UUID):
    return _current_user_id.set(user_id)


def reset_current_user(token) -> None:
    _current_user_id.reset(token)


def require_user_id() -> uuid.UUID:
    uid = _current_user_id.get()
    if uid is None:  # unreachable behind the middleware; fail closed anyway
        raise UnauthorizedError("Not authenticated")
    return uid