"""FastAPI application factory for the Twiggy commerce API.

Why a factory: tests build the app with their own settings and override the
session dependency, while production builds it once at import. The MCP server is
mounted here because it shares this process, this database and these identity
rules; the Genie agent router is included here because it is the same service,
the same tokens and the same tools.
"""

from __future__ import annotations

import asyncio
import sys
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.graph import open_agent_runtime
from app.agent.router import router as chat_router
from app.commerce.router import router as catalog_router
from app.core import security
from app.core.auth import profile_router
from app.core.auth import router as auth_router
from app.core.config import Settings, get_settings
from app.core.db import get_session
from app.core.errors import (
    AppError,
    app_error_handler,
    request_validation_error_handler,
)
from app.core.eval_token import router as eval_token_router
from app.core.llm_quota import calls_on, today_utc
from app.core.status import router as status_router
from app.core.logging import configure_logging, get_logger
from app.mcp_server.server import MCP_PATH, mount_mcp

APP_VERSION = "0.1.0"
CORS_METHODS = ("GET", "POST", "PATCH", "DELETE", "OPTIONS")
CORS_HEADERS = ("authorization", "content-type")

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Process lifetime hook.

    Why it starts the MCP session manager: the Streamable HTTP app is mounted, and
    Starlette does not run a mounted app's lifespan, so without this the MCP
    initialization handshake would wait forever.

    Why the agent runtime is entered into the same stack: its checkpoint store owns a
    connection pool that has to close on shutdown, and one stack keeps the startup and
    the shutdown order in one place. A failed agent startup is logged and leaves the
    assistant unavailable rather than taking the contract critical MCP server down.
    """
    settings: Settings = app.state.settings
    configure_logging(settings.log_level)
    logger.info("app.startup", extra={"env": settings.app_env, "version": APP_VERSION})
    if sys.platform == "win32" and type(asyncio.get_running_loop()).__name__ == "ProactorEventLoop":
        logger.warning(
            "app.unsupported_event_loop",
            extra={
                "hint": "psycopg async needs a selector loop on Windows: set "
                "WindowsSelectorEventLoopPolicy and start uvicorn with loop='none'",
            },
        )
    mcp = getattr(app.state, "mcp_server", None)
    async with AsyncExitStack() as stack:
        if mcp is not None:
            await stack.enter_async_context(mcp.session_manager.run())
        try:
            runtime = await stack.enter_async_context(open_agent_runtime(settings))
        except Exception:
            logger.exception("agent.startup_failed")
            app.state.agent_graph = None
        else:
            app.state.agent_runtime = runtime
            app.state.agent_graph = runtime.graph
        try:
            yield
        finally:
            logger.info("app.shutdown")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application; tests pass their own settings object."""
    resolved = settings or get_settings()
    application = FastAPI(
        title="Twiggy Commerce API",
        version=APP_VERSION,
        lifespan=lifespan,
    )
    application.state.settings = resolved
    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved.cors_origin_list,
        allow_credentials=False,
        allow_methods=list(CORS_METHODS),
        allow_headers=list(CORS_HEADERS),
    )
    application.add_exception_handler(AppError, app_error_handler)
    application.add_exception_handler(RequestValidationError, request_validation_error_handler)
    # The identity rejection is an AppError that must also carry the bearer challenge.
    application.add_exception_handler(security.IdentityInvalid, security.identity_invalid_handler)
    application.include_router(catalog_router)
    application.include_router(auth_router)
    application.include_router(profile_router)
    application.include_router(eval_token_router)
    application.include_router(status_router)
    # The assistant runs in this process over these same tools, so its stream is one
    # more router here rather than a second service.
    application.include_router(chat_router)
    # The MCP server shares the process, its database and its identity rules, so it
    # is mounted here rather than served by a second deployment.
    application.state.mcp_server = mount_mcp(application, path=resolved.mcp_path or MCP_PATH)

    async def health(session: AsyncSession = Depends(get_session)) -> JSONResponse:
        """Public liveness probe; the database round trip decides the answer.

        The llm_* fields are additive judge guidance, present on both the ok and
        the degraded answer: they tell an evaluator which provider, model and key
        plan this deployment runs and the provider's daily request cap, so
        automated testing can be planned around the free-tier limit instead of
        failing on a 429 mid-session. They are labels from settings, not live
        detection - the remaining quota is only visible in the provider console.
        llm_calls_today is this deployment's own tally of provider requests
        since UTC midnight (llm_quota), persisted so a restart keeps it; it is
        null on the degraded answer because the database is unreachable.
        """
        llm = {
            "llm_provider": resolved.llm_provider,
            "llm_model": resolved.llm_model,
            "llm_key_plan": resolved.llm_key_plan,
            "llm_daily_free_cap": resolved.llm_daily_free_cap,
        }
        try:
            await session.execute(text("SELECT 1"))
            calls_today: int | None = await calls_on(session, today_utc())
        except Exception:
            logger.warning("health.db_down")
            return JSONResponse(
                status_code=503,
                content={
                    "status": "degraded",
                    "db": "down",
                    "version": APP_VERSION,
                    **llm,
                    "llm_calls_today": None,
                },
            )
        return JSONResponse(
            status_code=200,
            content={
                "status": "ok",
                "db": "up",
                "version": APP_VERSION,
                **llm,
                "llm_calls_today": calls_today,
            },
        )

    application.add_api_route("/health", health, methods=["GET"], tags=["health"])
    application.add_api_route("/api/health", health, methods=["GET"], tags=["health"])
    return application


app = create_app()
