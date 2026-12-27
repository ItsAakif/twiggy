"""Shared test fixtures for database level tests.

Why: every test must run against a guarded test database, see the real seeded
catalogue, time travel with a frozen clock, and be unable to reach the network.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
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
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, SystemMessage
from langchain_core.messages import AIMessageChunk
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langgraph.checkpoint.memory import InMemorySaver
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.agent.graph import build_graph
from app.agent.llm import LlmConfigurationError, LlmGateway
from app.agent.tools_binding import TurnCapture
from app.core import security
from app.core.clock import FrozenClock, reset_clock, set_clock
from app.core.config import Settings
from app.core.db import get_session
from app.core.eval_token import LIMITER_STATE_ATTR, EvalTokenRateLimiter
from app.main import create_app
from app.mcp_server import auth as mcp_auth

# Enough of the router prompt to tell a router call from an assistant call.
ROUTER_PROMPT_MARKER = "You route exactly one customer message"
# A scripted tool call may ask for the confirmation id the turn just minted, so a test can
# reproduce the realistic case of a model holding a valid id and trying to place an order.
CONFIRMATION_PLACEHOLDER = "$last_confirmation_id"
CONFIRMATION_IN_TEXT = re.compile(r'"confirmation_id":\s*"([^"]+)"')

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
def no_quota_writes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep graph tests away from the quota table.

    Why: app.core.db builds its engine from the development .env at import
    time, so the graph-level count_calls would write to the development
    database during tests. The quota logic itself is tested directly in
    test_llm_quota.py with the rolled-back fixture session.
    """

    async def _noop(count: int, session: AsyncSession | None = None) -> None:
        return None

    monkeypatch.setattr("app.agent.graph.count_calls", _noop)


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


SignupUser = Callable[..., Awaitable[dict[str, Any]]]
EvalUser = Callable[..., Awaitable[dict[str, Any]]]

DEFAULT_TEST_PASSWORD = "correct-horse-9"


@pytest.fixture
def signup_user(client: httpx.AsyncClient) -> SignupUser:
    """Sign a user up over HTTP and return the token with ready to use bearer headers."""

    async def _signup(**profile: Any) -> dict[str, Any]:
        email = profile.pop("email", f"user-{uuid.uuid4().hex[:12]}@example.com")
        password = profile.pop("password", DEFAULT_TEST_PASSWORD)
        payload: dict[str, Any] = {"email": email, "password": password, **profile}
        response = await client.post("/api/auth/signup", json=payload)
        assert response.status_code == 201, response.text
        token = response.json()["token"]
        return {
            "email": email,
            "password": password,
            "token": token,
            "headers": {"Authorization": f"Bearer {token}"},
            "payload": payload,
        }

    return _signup


@pytest.fixture
def eval_user(client: httpx.AsyncClient) -> EvalUser:
    """Ask for an eval token over HTTP, the same way the MCP evaluators will."""

    async def _eval(**profile: Any) -> dict[str, Any]:
        response = await client.post("/api/eval/token", json=profile)
        assert response.status_code == 200, response.text
        token = response.json()["token"]
        return {"token": token, "headers": {"Authorization": f"Bearer {token}"}}

    return _eval


@pytest.fixture
def eval_limiter(app: FastAPI) -> Any:
    """Install a fresh limiter on this app so a burst never leaks into another test.

    It starts at the configured ceiling; a test lowers ``limit`` to prove the block
    without spending thirty requests.
    """
    limiter = EvalTokenRateLimiter(limit=app.state.settings.eval_token_rate_limit)
    setattr(app.state, LIMITER_STATE_ATTR, limiter)
    return limiter


MCP_TEST_URL = "http://twiggy.test/mcp"
McpConnect = Callable[..., Any]


@contextlib.asynccontextmanager
async def _mcp_session(application: FastAPI, headers: dict[str, str]) -> AsyncIterator[Any]:
    """Speak the real MCP protocol to the mounted endpoint without opening a socket.

    Why the pre-built client: the SDK transport takes an httpx client, so handing it
    one bound to this app keeps the whole exchange in process and offline.
    """
    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://twiggy.test",
        headers=headers,
        timeout=httpx.Timeout(30.0),
    ) as http:
        async with streamable_http_client(MCP_TEST_URL, http_client=http) as (
            read_stream,
            write_stream,
            _,
        ):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                yield session


@pytest.fixture
def mcp_session_source(db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    """Point MCP sessions at the test transaction, so tool writes roll back.

    Why: the tools open their own sessions from the process factory, which the
    environment points at the development database; a test needs them on this
    connection so they see its uncommitted rows and leave nothing behind.
    """
    monkeypatch.setattr(
        mcp_auth,
        "session_factory",
        async_sessionmaker(
            bind=db_session.bind,
            expire_on_commit=False,
            autoflush=False,
            # Why a savepoint: a tool rolls its own call back on a refusal, and that
            # must never discard the rows this test already wrote.
            join_transaction_mode="create_savepoint",
        ),
    )


@pytest.fixture
async def mcp_running(app: FastAPI, mcp_session_source: None) -> AsyncIterator[None]:
    """Run the app lifespan, which is what starts the MCP session manager.

    Why a background task: the manager enters an anyio task group that must be exited
    in the task that entered it, while pytest-asyncio finalizes an async fixture in a
    different task. The lifespan therefore lives in its own task for the whole test.
    """
    started = asyncio.Event()
    stopping = asyncio.Event()
    failures: list[BaseException] = []

    async def host() -> None:
        try:
            async with app.router.lifespan_context(app):
                started.set()
                await stopping.wait()
        except BaseException as exc:  # noqa: BLE001 - re-raised in the test task
            failures.append(exc)
            started.set()

    task = asyncio.create_task(host())
    await started.wait()
    if failures:
        raise failures[0]
    try:
        yield
    finally:
        stopping.set()
        await task


@pytest.fixture
def mcp_connect(app: FastAPI, mcp_running: None) -> McpConnect:
    """Open an MCP client session as the holder of the given bearer headers."""

    def _connect(headers: dict[str, str] | None = None) -> Any:
        return _mcp_session(app, headers or {})

    return _connect


# --- Genie agent fixtures (phase 5) ------------------------------------------------
# Added for the agent tests, which must prove graph behaviour without a provider key,
# without the network and without touching an existing fixture's contract.


def _blocks_text(content: list[Any]) -> str:
    """The visible text of a content block list, the way a provider returns one."""
    parts: list[str] = []
    for block in content:
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, dict) and str(block.get("type") or "text") == "text":
            text = block.get("text")
            if isinstance(text, str):
                parts.append(text)
    return "".join(parts)


def _block_extras(content: list[Any]) -> dict[str, Any]:
    """The provider extras attached to the text block, such as a thought signature."""
    for block in content:
        if isinstance(block, dict) and isinstance(block.get("extras"), dict):
            return dict(block["extras"])
    return {}


def _usage_block(usage: dict[str, int]) -> dict[str, int]:
    """The token block langchain expects, with the total always consistent."""
    block = dict(usage)
    block.setdefault("total_tokens", block["input_tokens"] + block["output_tokens"])
    return block


def _resolve_confirmation_placeholder(reply: AIMessage, messages: list[BaseMessage]) -> AIMessage:
    """Fill the marker with the minted confirmation id seen in this conversation."""
    if not reply.tool_calls:
        return reply
    if not any(
        value == CONFIRMATION_PLACEHOLDER
        for call in reply.tool_calls
        for value in (call.get("args") or {}).values()
    ):
        return reply
    minted = None
    for message in reversed(messages):
        content = getattr(message, "content", "")
        if not isinstance(content, str):
            continue
        found = CONFIRMATION_IN_TEXT.search(content)
        if found:
            minted = found.group(1)
            break
    if minted is None:
        return reply
    calls = [
        {
            **call,
            "args": {
                key: (minted if value == CONFIRMATION_PLACEHOLDER else value)
                for key, value in (call.get("args") or {}).items()
            },
        }
        for call in reply.tool_calls
    ]
    return reply.model_copy(update={"tool_calls": calls})


class ScriptedChatModel(BaseChatModel):
    """A deterministic stand-in for a provider model, scripted per role.

    Why: the agent tests are about the graph, the confirmation gate and the stream, not
    about a provider's formatting. The scripted model answers the router with JSON text
    and the assistant with prepared messages, so a test reads like the conversation it
    scripts and no test needs a key or a socket.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    router_replies: list[str] = Field(default_factory=list)
    agent_replies: list[AIMessage] = Field(default_factory=list)
    router_usage: dict[str, int] = Field(
        default_factory=lambda: {
            "input_tokens": 100,
            "output_tokens": 20,
            "total_tokens": 120,
        }
    )
    agent_usage: dict[str, int] = Field(
        default_factory=lambda: {
            "input_tokens": 200,
            "output_tokens": 40,
            "total_tokens": 240,
        }
    )
    router_calls: int = 0
    agent_calls: int = 0
    router_fallback: str = '{"action": "act", "reason": "scripted default"}'
    agent_fallback: str = "Okay."
    # Lets a test hold a turn open long enough for the stream heartbeat to fire.
    delay_seconds: float = 0.0
    # How many chunks an answer arrives in. A real provider streams token groups, which is
    # the shape that leaked router output into the transcript, so a test can reproduce it.
    stream_pieces: int = 1
    # When set, calls fail; fail_times limits how many, zero means every call.
    failure_message: str | None = None
    failure_kind: str = "configuration"
    fail_times: int = 0
    failures_used: int = 0

    @property
    def _llm_type(self) -> str:
        return "twiggy-scripted"

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        """Tool binding is a no-op: the script decides which tool call comes next."""
        return self

    def _is_router(self, messages: list[BaseMessage]) -> bool:
        first = messages[0] if messages else None
        content = getattr(first, "content", "")
        return isinstance(first, SystemMessage) and isinstance(content, str) and content.startswith(
            ROUTER_PROMPT_MARKER
        )

    def _pick(self, messages: list[BaseMessage]) -> AIMessage:
        if self._is_router(messages):
            reply = (
                self.router_replies[self.router_calls]
                if self.router_calls < len(self.router_replies)
                else self.router_fallback
            )
            self.router_calls += 1
            return AIMessage(content=reply, usage_metadata=_usage_block(self.router_usage))
        reply = (
            self.agent_replies[self.agent_calls]
            if self.agent_calls < len(self.agent_replies)
            else AIMessage(content=self.agent_fallback, usage_metadata=_usage_block(self.agent_usage))
        )
        self.agent_calls += 1
        reply = _resolve_confirmation_placeholder(reply, messages)
        if reply.usage_metadata is None:
            reply = reply.model_copy(update={"usage_metadata": _usage_block(self.agent_usage)})
        return reply

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        if self.failure_message and (self.fail_times == 0 or self.failures_used < self.fail_times):
            self.failures_used += 1
            if self.failure_kind == "transient":
                raise RuntimeError(self.failure_message)
            raise LlmConfigurationError(self.failure_message)
        return ChatResult(generations=[ChatGeneration(message=self._pick(messages))])

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        if self.delay_seconds:
            await asyncio.sleep(self.delay_seconds)
        return self._generate(messages, stop=stop, run_manager=run_manager, **kwargs)

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> Any:
        """Answer in chunks, the way a provider streams one.

        Why this exists: langgraph's messages stream mode carries token chunks, and the live
        run that found the delta leak used exactly that shape. A scripted model that streams
        keeps the chunked path, and the frames built from it, testable without a key. The
        whole answer arrives as one chunk by default and in stream_pieces chunks when a test
        asks for the token group shape, so existing tests keep one frame.
        """
        result = await self._agenerate(messages, stop=stop, run_manager=run_manager, **kwargs)
        reply = result.generations[0].message
        content = reply.content
        blocks = content if isinstance(content, list) else None
        text = content if isinstance(content, str) else _blocks_text(content)
        extras = _block_extras(blocks) if blocks is not None else {}
        calls = [dict(call) for call in (getattr(reply, "tool_calls", None) or [])]
        pieces = max(1, min(self.stream_pieces, len(text) or 1))
        size = max(1, len(text) // pieces) if text else 0
        groups = [text[index : index + size] for index in range(0, len(text), size)] if text else [""]
        for index, group in enumerate(groups):
            last = index == len(groups) - 1
            if blocks is None:
                streamed: Any = group
            else:
                # A streaming provider sends text blocks too. Only the final chunk carries
                # the extras, which is how the aggregated message ends up with a signature
                # beside its text, exactly the shape a live run produced.
                block: dict[str, Any] = {"type": "text", "text": group}
                if last and extras:
                    block["extras"] = extras
                streamed = [block]
            chunk = AIMessageChunk(
                content=streamed,
                tool_calls=calls if index == 0 else [],
                usage_metadata=reply.usage_metadata if last else None,
            )
            yield ChatGenerationChunk(message=chunk)


@pytest.fixture
def scripted_model() -> ScriptedChatModel:
    """A fresh scripted model per test, so call counters never leak between tests."""
    return ScriptedChatModel()


@pytest.fixture
def agent_settings(settings: Settings) -> Settings:
    """Settings pinned to the in-process tool transport and the in-memory checkpointer.

    Why in process: the agent tests must not need a listening socket, and the MCP
    transport is exercised by the transport test and the live smoke instead.
    """
    return settings.model_copy(
        update={
            "app_env": "test",
            "agent_tool_transport": "inprocess",
            "checkpointer": "memory",
            "llm_provider": "gemini",
            "llm_model": "gemini-3.5-flash-lite",
            "llm_temperature": 0.0,
        }
    )


@pytest.fixture
def agent_graph(agent_settings: Settings, scripted_model: ScriptedChatModel) -> Any:
    """The compiled graph with the scripted model and a memory checkpointer."""
    gateway = LlmGateway(agent_settings, scripted_model)
    return build_graph(gateway=gateway, settings=agent_settings, checkpointer=InMemorySaver())


MakeTurn = Callable[..., Awaitable[TurnCapture]]


@pytest.fixture
def make_turn(
    db_session: AsyncSession, agent_settings: Settings
) -> MakeTurn:
    """Build the per-turn capture for a token's owner, as the chat router does."""

    async def _make(
        token: str, session_id: str = "session-1", settings: Settings | None = None
    ) -> TurnCapture:
        claims = security.decode_access_token(token)
        account = await security.load_account(db_session, security.subject_id(claims))
        return TurnCapture(
            account=account,
            session_id=session_id,
            turn_id=str(uuid.uuid4()),
            settings=settings or agent_settings,
        )

    return _make


# --- Genie chat stream fixtures (phase 5, chat SSE) --------------------------------
# These belong to the increment that adds the router, so the import is local: the graph
# fixtures above must collect without the chat stream module existing.


@pytest.fixture
def chat_app(
    app: FastAPI,
    monkeypatch: pytest.MonkeyPatch,
    agent_settings: Settings,
    agent_graph: Any,
) -> FastAPI:
    """The real app with the agent wired in, as the lifespan would wire it.

    Why override state instead of running the lifespan: the chat endpoint reads its
    settings and its compiled graph from the app state, and this keeps the test on the
    in-memory checkpointer and the scripted model.
    """
    from app.agent.router import TurnRegistry

    monkeypatch.setattr(app.state, "settings", agent_settings, raising=False)
    monkeypatch.setattr(app.state, "agent_graph", agent_graph, raising=False)
    # A fresh registry per test, so a replayed turn never leaks across tests.
    monkeypatch.setattr(
        app.state,
        "chat_registry",
        TurnRegistry(capacity=agent_settings.chat_turn_cache_size),
        raising=False,
    )
    return app
