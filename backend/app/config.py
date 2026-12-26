from functools import lru_cache
from pathlib import Path
from typing import List

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
ENV_FILE = BACKEND_DIR / ".env"

# Load .env into environment if present (never overrides already-set env vars)
load_dotenv(ENV_FILE, override=False)


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    app_name: str = Field(default="Twiggy Genie API")
    app_env: str = Field(default="development")
    debug: bool = Field(default=True)

    database_url: str = Field(default="sqlite:///./twiggy_genie.db")
    dataset_dir: str = Field(default="../dataset")

    # Secrets must be supplied via environment variables in production.
    jwt_secret_key: str = Field(default="")
    jwt_algorithm: str = Field(default="HS256")
    access_token_expire_minutes: int = Field(default=60, ge=1)

    order_confirmation_ttl_seconds: int = Field(default=300, ge=30)

    # Delivery ETA & pricing assumptions (configurable)
    avg_delivery_speed_kmh: float = Field(default=25.0, gt=0)
    delivery_base_fee: int = Field(default=25, ge=0)
    delivery_fee_per_km: int = Field(default=5, ge=0)
    high_value_order_threshold: int = Field(default=2000, gt=0)

    # Order status simulator (strictly disabled by default; development-only opt-in)
    order_simulator_enabled: bool = Field(default=False)
    order_simulator_interval_seconds: float = Field(default=15.0, gt=0)

    gemini_api_key: str = Field(default="")
    gemini_model: str = Field(default="gemini-2.5-flash")
    gemini_timeout_seconds: float = Field(default=30.0, gt=0)
    gemini_max_tool_rounds: int = Field(default=8, ge=1, le=20)
    mcp_server_url: str = Field(default="")

    cors_origins: str = Field(default="http://localhost:5173,http://127.0.0.1:5173")

    # Frontend URL & optional SMTP configuration for password reset & invitation emails
    app_frontend_url: str = Field(default="http://127.0.0.1:5173")
    password_reset_ttl_minutes: int = Field(default=30, ge=5, le=120)
    invitation_ttl_hours: int = Field(default=72, ge=1, le=336)
    smtp_host: str = Field(default="")
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str = Field(default="")
    smtp_password: str = Field(default="")
    smtp_from_email: str = Field(default="no-reply@twiggy-genie.local")
    smtp_from_name: str = Field(default="Twiggy Genie")
    smtp_use_tls: bool = Field(default=True)

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @property
    def resolved_database_url(self) -> str:
        """Resolve relative SQLite paths against backend/ for consistent execution."""
        prefix = "sqlite:///"
        if self.database_url.startswith(prefix) and self.database_url != "sqlite:///:memory:":
            raw_path = self.database_url[len(prefix):]
            path = Path(raw_path)
            if not path.is_absolute():
                resolved = (BACKEND_DIR / path).resolve()
                return f"{prefix}{resolved.as_posix()}"
        return self.database_url

    @property
    def resolved_dataset_dir(self) -> Path:
        """Resolve dataset directory path reliably from any working directory."""
        path = Path(self.dataset_dir)
        if not path.is_absolute():
            path = (BACKEND_DIR / path).resolve()
        return path

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
