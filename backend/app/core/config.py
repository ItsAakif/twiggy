"""Validated application settings, read once from the environment.

Why: every module reads configuration through this one object so a malformed
value fails at startup instead of halfway through a request.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# The fake secret shipped in .env.example; production must never run with it.
PLACEHOLDER_JWT_SECRET = "replace-with-64-hex-chars"
REQUIRED_DB_URL_PREFIX = "postgresql+psycopg://"


class Settings(BaseSettings):
    """Runtime configuration. Environment variable names are the upper case field names."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_env: Literal["development", "test", "production"] = "development"
    app_name: str = "twiggy-genie"
    log_level: str = "INFO"
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_origins: str = "http://localhost:5173"

    database_url: str
    test_database_url: str
    db_pool_size: int = 5
    db_max_overflow: int = 5
    db_echo: bool = False

    jwt_secret: str = Field(min_length=32)
    # Pinned to one algorithm: a changed environment value must fail at startup
    # instead of silently accepting tokens signed some other way.
    jwt_algorithm: Literal["HS256"] = "HS256"
    jwt_issuer: str = "twiggy"
    jwt_audience: str = "twiggy-api"
    access_token_ttl_minutes: int = 1440
    eval_token_ttl_minutes: int = 10080

    argon2_time_cost: int = 3
    argon2_memory_cost: int = 65536
    argon2_parallelism: int = 4

    confirmation_ttl_seconds: int = 300
    budget_confirm_threshold_inr: int = 2000
    max_cart_quantity: int = 20
    delivery_fee_inr: int = 0

    avg_city_speed_kmh: float = 20.0
    handling_buffer_minutes: float = 5.0
    accept_delay_minutes: float = 2.0
    prepare_delay_minutes: float = 5.0
    out_for_delivery_ratio: float = 0.6
    enforce_open_hours: bool = False

    mcp_path: str = "/mcp"
    dataset_dir: str = "../dataset"
    seed_on_startup: bool = False
    eval_token_rate_limit: int = 30
    # Comma separated proxy addresses whose X-Forwarded-For header may be believed.
    trusted_proxy_ips: str = ""

    @field_validator("database_url", "test_database_url")
    @classmethod
    def _require_psycopg_driver(cls, value: str) -> str:
        if not value.startswith(REQUIRED_DB_URL_PREFIX):
            raise ValueError(
                f"database url must start with {REQUIRED_DB_URL_PREFIX} so the async "
                "engine and the seed script use the same psycopg 3 driver"
            )
        return value

    @field_validator("jwt_secret")
    @classmethod
    def _reject_example_secret(cls, value: str, info: object) -> str:
        values = getattr(info, "data", {}) or {}
        if values.get("app_env") == "production" and value == PLACEHOLDER_JWT_SECRET:
            raise ValueError("JWT_SECRET still holds the .env.example placeholder")
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        """Split the comma separated origin list once, for the CORS middleware."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def trusted_proxy_ip_set(self) -> frozenset[str]:
        """Parse the trusted proxy list once per call; empty means trust no header."""
        return frozenset(
            entry.strip() for entry in self.trusted_proxy_ips.split(",") if entry.strip()
        )

    @property
    def is_test(self) -> bool:
        return self.app_env == "test"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process wide settings singleton."""
    return Settings()
