"""FastAPI application factory for the Twiggy commerce API.

Why a factory: tests build the app with their own settings and override the
session dependency, while production builds it once at import. The MCP mount and
the agent router are added by later phases; this module stays small enough to
read in one screen.
"""

from __future__ import annotations

import asyncio
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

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
from app.core.logging import configure_logging, get_logger

APP_VERSION = "0.1.0"
CORS_METHODS = ("GET", "POST", "PATCH", "DELETE", "OPTIONS")
CORS_HEADERS = ("authorization", "content-type")

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Process lifetime hook.

    Why it exists already: phase 3 mounts the MCP Streamable HTTP app, whose
    session manager must be started from this parent lifespan because mounted
    sub applications do not run their own.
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
    try:
        yield
    finally:
        logger.info("app.shutdown")
        # Phase 3: await mcp.session_manager.run() is started here and stopped here.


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

    async def health(session: AsyncSession = Depends(get_session)) -> JSONResponse:
        """Public liveness probe; the database round trip decides the answer."""
        try:
            await session.execute(text("SELECT 1"))
        except Exception:
            logger.warning("health.db_down")
            return JSONResponse(
                status_code=503,
                content={"status": "degraded", "db": "down", "version": APP_VERSION},
            )
        return JSONResponse(
            status_code=200,
            content={"status": "ok", "db": "up", "version": APP_VERSION},
        )

    application.add_api_route("/health", health, methods=["GET"], tags=["health"])
    application.add_api_route("/api/health", health, methods=["GET"], tags=["health"])
    return application


app = create_app()
