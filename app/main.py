from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api import eval as eval_api
from app.api.v1 import auth, cart, menus, orders, profile, restaurants, chat
from app.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.database.connection import engine

from contextlib import asynccontextmanager
from app.mcp.server import mcp_gateway


settings = get_settings()

@asynccontextmanager
async def lifespan(_: FastAPI):
    async with mcp_gateway.run():
        yield

app = FastAPI(title=settings.app_name, version="0.1.0", debug=settings.app_debug, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
register_exception_handlers(app)

app.include_router(auth.router, prefix="/api/v1")
app.include_router(profile.router, prefix="/api/v1")
app.include_router(restaurants.router, prefix="/api/v1")
app.include_router(menus.router, prefix="/api/v1")
app.include_router(cart.router, prefix="/api/v1")
app.include_router(orders.router, prefix="/api/v1")
app.include_router(chat.router, prefix="/api/v1")  
app.include_router(eval_api.router)


@app.get("/health", tags=["system"])
def health():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ok", "db": "up", "env": settings.app_env}
    except Exception:
        return JSONResponse({"status": "degraded", "db": "down"}, status_code=503)

app.mount("/", mcp_gateway)