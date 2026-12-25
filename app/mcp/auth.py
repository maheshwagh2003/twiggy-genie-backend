import anyio
from starlette.datastructures import Headers
from starlette.responses import JSONResponse

from app.database.connection import SessionLocal
from app.mcp.context import reset_current_user, set_current_user
from app.services import auth_service


def _resolve_user_id(raw_token: str):
    with SessionLocal() as db:
        user = auth_service.resolve_mcp_token(db, raw_token)
        return user.id if user else None


def _unauthorized(message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": "unauthorized", "message": message}}, status_code=401,
                        headers={"WWW-Authenticate": "Bearer"})


class McpAuthMiddleware:
    """Pure ASGI middleware: no request reaches the MCP SDK without a valid, unexpired, unrevoked token."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        scheme, _, token = Headers(scope=scope).get("authorization", "").partition(" ")
        token = token.strip()
        if scheme.lower() != "bearer" or not token:
            return await _unauthorized("Missing bearer token")(scope, receive, send)
        user_id = await anyio.to_thread.run_sync(_resolve_user_id, token)
        if user_id is None:
            return await _unauthorized("Invalid, expired or revoked token")(scope, receive, send)
        ctx = set_current_user(user_id)
        try:
            await self.app(scope, receive, send)
        finally:
            reset_current_user(ctx)