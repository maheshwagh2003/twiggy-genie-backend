from functools import lru_cache

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from pathlib import Path
from decimal import Decimal


PROJECT_ROOT = Path(__file__).resolve().parents[2]

class Settings(BaseSettings):
    
    model_config = SettingsConfigDict(
                env_file=PROJECT_ROOT / ".env",
                env_file_encoding="utf-8",
                extra="ignore"
            )
    
    # model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Twiggy Genie"
    app_env: str = "local"
    app_debug: bool = False
    app_host: str = "0.0.0.0"
    app_port: int = 8000

    database_url: str = ""

    jwt_secret: str  # required: startup fails if missing
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    mcp_token_expire_days: int = 30

    llm_provider: str = "nvdia-nmi"
    llm_api_key: str = ""
    llm_model: str = ""
    llm_base_url: str = ""

    frontend_url: str = "https://twiggy-genie-frontend-maheshwagh-git-main-ai-6c03.vercel.app"
    cors_origins: str = (
    "http://localhost:5173,"
    "https://twiggy-genie-frontend-maheshwagh-git-main-ai-6c03.vercel.app"
)

    mcp_base_url: str = "http://localhost:8000"
    mcp_endpoint: str = "/mcp"

    confirmation_expiry_seconds: int = 300
    order_simulator_enabled: bool = True

    dataset_dir: str = "../dataset/raw"
    eval_rate_limit_per_minute: int = 120
    
    delivery_fee: Decimal = Decimal("0")
    travel_speed_kmph: float = 20.0
    handling_minutes: int = 5
    simulator_speed: float = 1.0  # 1.0 = real time; raise only for demos
    
    llm_enable_thinking: bool = False
    llm_temperature: float = 0.2
    llm_max_tokens: int = 2048
    llm_timeout_seconds: int = 60
    agent_max_steps: int = 6
    agent_history_messages: int = 40
    
    
    

    @field_validator("database_url")
    @classmethod
    def _use_psycopg_driver(cls, v: str) -> str:
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v

    @model_validator(mode="after")
    def _check_secret(self):
        if self.app_env != "local" and len(self.jwt_secret) < 32:
            raise ValueError("JWT_SECRET must be at least 32 characters outside local")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
