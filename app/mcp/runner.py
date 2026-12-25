import logging
import uuid

import anyio
from mcp.server.fastmcp.exceptions import ToolError

from app.core.exceptions import AppError
from app.database.connection import SessionLocal
from app.mcp.context import require_user_id

log = logging.getLogger("twiggy.mcp")


def parse_uuid(value: str, field: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except ValueError:
        raise AppError(f"{field} must be a valid UUID", code="invalid_id", status_code=422)


async def run_tool(fn):
    """fn(db, user_id) -> result. The user id comes ONLY from the authenticated token."""
    user_id = require_user_id()

    def work():
        with SessionLocal() as db:
            try:
                return fn(db, user_id)
            except AppError as e:
                raise ToolError(f"[{e.code}] {e.message}") from e
            except ToolError:
                raise
            except Exception as e:  # never leak internals to the model
                log.exception("MCP tool failed")
                raise ToolError("[internal_error] Something went wrong. Please try again.") from e

    return await anyio.to_thread.run_sync(work)