"""Validated application settings, read once from the environment.

Why: every module reads configuration through this one object so a malformed
value fails at startup instead of halfway through a request.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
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
    # Name of a header that the hosting edge OVERWRITES with the real client address, for
    # example "true-client-ip" on Render. Empty (the default) means no header is believed
    # and the rate limiter keys on the socket peer, which is the fail-closed default: a
    # header that is merely appended to would let any client pick its own bucket. The value
    # is only read while the direct peer is a private address, so a container reached
    # directly from the internet cannot use it at all.
    client_ip_header: str = ""

    # --- Genie agent (phase 5) -------------------------------------------------
    # One provider switch for the whole agent: nothing else in the graph names a
    # provider, so a swap is one environment change and one factory edit.
    llm_provider: Literal["gemini", "openrouter", "groq"] = "gemini"
    # Why flash-lite as the default: the free tier for the plain flash models has a
    # very tight daily request cap, while the lite variants get the most generous
    # quota and still support tool calling, which the agent requires. The exact
    # model id and the per-project limits must be verified in the AI Studio console
    # rate limit page before a live eval run; this value is only the default.
    # Why 3.5 and not 2.5: gemini-2.5-flash-lite answers HTTP 404 for new users with
    # "no longer available to new users", and that message points at 3.5-flash-lite
    # (source: live API response against the owner's key, 2026-12-23). The same check
    # confirmed that gemini-3.5-flash-lite supports tool calling, which the agent needs.
    llm_model: str = "gemini-3.5-flash-lite"
    # Shown publicly via /health so an evaluator can plan a session against the
    # provider's daily request cap instead of failing on a 429 mid-session.
    # Measured on the owner's key: the free tier answered 429 RESOURCE_EXHAUSTED
    # with quotaValue 500 (GenerateRequestsPerDayPerProjectPerModel-FreeTier) on
    # 2026-12-25. This is a label from settings, not a live detection - update it
    # when the provider, model or plan changes, and check the provider console
    # for the exact remaining quota at judging time.
    llm_daily_free_cap: int = 500
    # Also shown via /health: which plan the deployed key is on. The owner sets
    # this honestly ("free" while on the free tier, "paid" after an upgrade);
    # the provider API does not expose the plan, so this is a label, not detection.
    llm_key_plan: str = "free"
    # Zero for reproducible eval runs: tool choice and route choice must not wobble.
    llm_temperature: float = 0.0
    # Thinking budget for the gemini provider. None (the default) omits the field so
    # the model keeps its own default: gemini-3.5-flash-lite rejects thinkingBudget=0
    # with 400 INVALID_ARGUMENT (live API response against the owner's key,
    # 2026-12-23), and the langchain workaround for that only covers the model name
    # 'gemini-2.5-flash'. The unset default already means minimal thinking here.
    # Set LLM_THINKING_BUDGET only for a model that accepts an explicit budget.
    llm_thinking_budget: int | None = None
    # Owner direction of 2026-12-22: gemini (gemini-3.5-flash-lite) is the default
    # provider, superseding the earlier "Groq default" gate answer. The model id and the
    # per-project limits must be confirmed in the provider console before a live run.
    # A failing provider call is retried with exponential backoff, and every attempt is
    # counted in the usage log so a rate limited run reports its retries honestly.
    llm_max_attempts: int = 3
    llm_retry_base_seconds: float = 0.5
    # Provider keys are optional at startup so tests and imports never need one; a
    # missing key fails when a live call is attempted, not when the process boots.
    gemini_api_key: SecretStr | None = None
    openrouter_api_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None

    # How the agent reaches the eight tools. 'mcp' speaks the real /mcp endpoint
    # over loopback with an internally minted token for the same user, so the
    # assistant path and the external assistant path are literally the same server.
    agent_tool_transport: Literal["mcp", "inprocess"] = "mcp"
    # Empty means derive the loopback URL from api_port and mcp_path below.
    agent_mcp_url: str = ""
    agent_mcp_timeout_seconds: float = 30.0
    # Per turn budgets: a stuck model must not spend an unbounded amount.
    agent_max_model_calls: int = 8
    agent_max_tool_calls: int = 12
    # 'postgres' keeps a parked confirmation across restarts and workers; 'memory'
    # is the fallback for tests and for a dev machine without a database.
    checkpointer: Literal["postgres", "memory"] = "postgres"
    # Server sent event heartbeat. Production streams ping every 15 seconds.
    chat_ping_seconds: float = 15.0
    # How many finished turns per process are kept for client_turn_id replay.
    chat_turn_cache_size: int = 256
    chat_max_message_chars: int = 2000
    # How long a chat stream stays open after its own run.end to push live order status
    # changes (brief requirement G3). Zero disables the watch, and zero is the default on
    # purpose: the committed frontend stores order.status in its reducer but no view renders
    # it yet, so holding every stream open would cost a socket for nothing. Set
    # CHAT_ORDER_WATCH_SECONDS (for example 45) once the frontend increment that renders it
    # lands, and a stream opened while the caller has orders in flight keeps pushing their
    # lifecycle until the window closes or every watched order is terminal.
    chat_order_watch_seconds: float = 0.0
    # How often the watch re-resolves the status of the caller's in-flight orders while the
    # stream is open. Small enough that a customer sees a change within a minute, large
    # enough that a watching stream costs a handful of short reads, never a busy loop.
    chat_order_watch_tick_seconds: float = 5.0
    # How many of the caller's most recent orders one stream watches at most.
    chat_order_watch_max_orders: int = 3

    @field_validator("llm_thinking_budget", mode="before")
    @classmethod
    def _empty_thinking_budget_means_unset(cls, value: object) -> object:
        # An empty or blank env line means "leave the field out of the request", not zero,
        # because a trailing space in a hand edited .env must not break startup.
        if isinstance(value, str) and not value.strip():
            return None
        return value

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

    @property
    def agent_mcp_endpoint(self) -> str:
        """The URL the agent's MCP transport dials, loopback to this same process.

        Why derived rather than required: the service must work on a laptop and on a
        host without a second setting, and an explicit override stays available for a
        deployment where the port differs from API_PORT.
        """
        if self.agent_mcp_url.strip():
            return self.agent_mcp_url.strip()
        path = self.mcp_path or "/mcp"
        return f"http://127.0.0.1:{self.api_port}{path}"


# Price per million tokens as (input, output), used to report a real cost per turn.
# Sources read on 2026-12-22:
# - Gemini Flash-Lite and Flash: Google AI Studio pricing page / the aggregated
#   mirrors aicost.tools and pricepertoken.com that track it. The 3.5 Flash-Lite pair
#   below carries the published Flash-Lite tier price forward, because the pricing page
#   for that model id had no separate entry when this was written on 2026-12-23; confirm
#   it on the AI Studio pricing page before publishing any cost figure.
# - Groq llama-3.3-70b-versatile: Groq pricing page (0.59 / 0.79).
# - OpenRouter passes the upstream provider price through, so the default entry is
#   the OpenAI list price for gpt-4o-mini (0.15 / 0.60).
# A model that is not listed here fails fast when a live model is built, because a
# silent 0.00 in an eval report would be a false number.
MODEL_PRICE_PER_MTOK: dict[str, dict[str, tuple[float, float]]] = {
    "gemini": {
        # Retired for new users per the live 404 on 2026-12-23, kept so an older
        # configuration still prices rather than failing at startup.
        "gemini-2.5-flash-lite": (0.10, 0.40),
        "gemini-3.5-flash-lite": (0.10, 0.40),
        "gemini-2.5-flash": (0.30, 2.50),
    },
    "openrouter": {
        "openai/gpt-4o-mini": (0.15, 0.60),
        "google/gemini-2.5-flash-lite": (0.10, 0.40),
    },
    "groq": {
        "llama-3.3-70b-versatile": (0.59, 0.79),
        "llama-3.1-8b-instant": (0.05, 0.08),
    },
}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process wide settings singleton."""
    return Settings()
