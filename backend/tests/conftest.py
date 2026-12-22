"""Shared test fixtures for database level tests.

Why: every test must run against a guarded test database, see the real seeded
catalogue, time travel with a frozen clock, and be unable to reach the network.
"""

from __future__ import annotations

import asyncio
import os
import socket
import subprocess
import sys
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.clock import FrozenClock, reset_clock, set_clock
from app.core.config import Settings
from app.core.db import get_session
from app.main import create_app

BACKEND_DIR = Path(__file__).resolve().parents[1]
SEED_SCRIPT = BACKEND_DIR.parent / "dataset" / "seed.py"
TEST_DB_SUFFIX = "_test"
ALLOW_NON_TEST_DB_ENV = "TEST_ALLOW_NON_TEST_DB"
BENGALURU_LAT = 12.9716
BENGALURU_LNG = 77.5946


def _database_name(url: str) -> str:
    return url.rsplit("/", 1)[-1].split("?", 1)[0]


# psycopg's async connection refuses the default proactor loop that Windows picks.
if sys.platform == "win32" and hasattr(asyncio, "WindowsSelectorEventLoopPolicy"):
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


@pytest.fixture(scope="session")
def settings() -> Settings:
    """Settings pinned at the test database, refusing anything that is not clearly a test db."""
    current = Settings()
    name = _database_name(current.test_database_url)
    if not name.endswith(TEST_DB_SUFFIX) and os.environ.get(ALLOW_NON_TEST_DB_ENV) != "1":
        pytest.exit(
            f"refusing to run tests against database {name!r}: the name must end with "
            f"{TEST_DB_SUFFIX} or set {ALLOW_NON_TEST_DB_ENV}=1 to override",
            returncode=2,
        )
    return current


def _test_env(settings: Settings) -> dict[str, str]:
    """Point child processes at the test database instead of the development one."""
    env = dict(os.environ)
    env["DATABASE_URL"] = settings.test_database_url
    env["APP_ENV"] = "test"
    return env


def _run(command: list[str], label: str, env: dict[str, str]) -> None:
    result = subprocess.run(
        command,
        cwd=str(BACKEND_DIR),
        capture_output=True,
        text=True,
        env=env,
        timeout=600,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"{label} failed with exit code {result.returncode}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )


@pytest.fixture(scope="session")
def seeded_db(settings: Settings) -> None:
    """Migrate the test database and seed it once, so per test rollbacks keep the rows."""
    env = _test_env(settings)

    migrate = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(BACKEND_DIR),
        capture_output=True,
        text=True,
        env=env,
        timeout=600,
    )
    if migrate.returncode != 0:
        # Fallback for scratch databases where alembic is unavailable.
        from sqlalchemy import create_engine

        from app.core.db import Base
        from app.core import models  # noqa: F401

        sync_engine = create_engine(settings.test_database_url)
        Base.metadata.create_all(sync_engine)
        sync_engine.dispose()

    _run([sys.executable, str(SEED_SCRIPT)], "seed script", env)


@pytest.fixture
async def db_session(settings: Settings) -> AsyncIterator[AsyncSession]:
    """Session inside one outer transaction that is rolled back after each test."""
    engine = create_async_engine(settings.test_database_url, poolclass=NullPool)
    connection = await engine.connect()
    transaction = await connection.begin()
    session = AsyncSession(bind=connection, expire_on_commit=False)
    try:
        yield session
    finally:
        await session.close()
        if transaction.is_active:
            await transaction.rollback()
        await connection.close()
        await engine.dispose()


@pytest.fixture
def frozen_clock() -> FrozenClock:
    """Install a frozen clock so simulator and confirmation tests are deterministic."""
    clock = FrozenClock()
    set_clock(clock)
    try:
        yield clock
    finally:
        reset_clock()


MakeUser = Callable[..., Awaitable[uuid.UUID]]


@pytest.fixture
def make_user(db_session: AsyncSession) -> MakeUser:
    """Insert a user plus profile directly, with a diet and city-centre address by default."""

    async def _make_user(profile: dict[str, Any] | None = None) -> uuid.UUID:
        values = dict(profile or {})
        user_id = (
            await db_session.execute(
                text(
                    "INSERT INTO users (source, email, password_hash) "
                    "VALUES ('eval', NULL, NULL) RETURNING id"
                )
            )
        ).scalar_one()
        await db_session.execute(
            text(
                """
                INSERT INTO user_profiles (
                    user_id, display_name, phone, diet, allergens, default_budget_inr,
                    address_line, city, lat, lng
                ) VALUES (
                    :user_id, :display_name, :phone, :diet, CAST(:allergens AS text[]),
                    :default_budget_inr, :address_line, :city, :lat, :lng
                )
                """
            ),
            {
                "user_id": user_id,
                "display_name": values.get("display_name"),
                "phone": values.get("phone"),
                "diet": values.get("diet", "nonveg"),
                "allergens": values.get("allergens", []),
                "default_budget_inr": values.get("default_budget_inr"),
                "address_line": values.get("address_line"),
                "city": values.get("city", "Bengaluru"),
                "lat": values.get("lat", BENGALURU_LAT),
                "lng": values.get("lng", BENGALURU_LNG),
            },
        )
        return user_id

    return _make_user


def _address_is_local(address: Any) -> bool:
    if isinstance(address, str):
        return address.startswith(("/", "\\", "\\\\.")) or address in {
            "localhost",
            "127.0.0.1",
            "::1",
        }
    if isinstance(address, tuple) and address:
        host = address[0]
        if isinstance(host, bytes):
            host = host.decode("ascii", "ignore")
        return isinstance(host, str) and (
            host in {"localhost", "127.0.0.1", "::1", "0.0.0.0"} or host.startswith("127.")
        )
    return False


@pytest.fixture(autouse=True)
def block_outbound_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Allow the local Postgres container only, so a stray HTTP client call fails loudly."""
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex

    def guarded_connect(self: socket.socket, address: Any, *args: Any, **kwargs: Any) -> Any:
        if not _address_is_local(address):
            raise RuntimeError(f"outbound network access is blocked in tests: {address!r}")
        return real_connect(self, address, *args, **kwargs)

    def guarded_connect_ex(self: socket.socket, address: Any, *args: Any, **kwargs: Any) -> Any:
        if not _address_is_local(address):
            raise RuntimeError(f"outbound network access is blocked in tests: {address!r}")
        return real_connect_ex(self, address, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)


@pytest.fixture
def app(settings: Settings, db_session: AsyncSession) -> Iterator[FastAPI]:
    """Build the real app and point its session dependency at the test transaction.

    Why the override: app.core.db creates its engine from the development .env at
    import time, so without it the app would never see the migrated test database.
    """
    application = create_app(settings)

    async def _session_override() -> AsyncIterator[AsyncSession]:
        yield db_session

    application.dependency_overrides[get_session] = _session_override
    try:
        yield application
    finally:
        application.dependency_overrides.clear()


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    """HTTP client that calls the ASGI app in process, so tests never open a socket."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://twiggy.test") as http:
        yield http
