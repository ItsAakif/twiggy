"""Bearer authentication for the MCP transport, plus the identity helper tools use.

Why a pure ASGI middleware: Streamable HTTP answers with an event stream, and a
BaseHTTPMiddleware would buffer that body. Every method is guarded because POST,
GET and DELETE all carry the token and must be refused together.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core import security
from app.core.db import async_session_maker
from app.core.security import WWW_AUTHENTICATE, Account, IdentityInvalid

if TYPE_CHECKING:
    from mcp.server.fastmcp import Context

# One refusal body for every cause: an MCP client must see a protocol error, and
# telling expired from forged would confirm which part of a guessed token was close.
JSONRPC_UNAUTHORIZED = -32001
UNAUTHORIZED_BODY: dict[str, object] = {
    "jsonrpc": "2.0",
    "id": None,
    "error": {"code": JSONRPC_UNAUTHORIZED, "message": "unauthorized"},
}

# The stateless transport answers on POST only: a GET would open a standing event
# stream that never completes, pinning a connection and a session task per caller.
JSONRPC_METHOD_NOT_ALLOWED = -32000
METHOD_NOT_ALLOWED_BODY: dict[str, object] = {
    "jsonrpc": "2.0",
    "id": None,
    "error": {"code": JSONRPC_METHOD_NOT_ALLOWED, "message": "method not allowed"},
}
ALLOWED_METHODS = "POST"

SessionFactory = async_sessionmaker[AsyncSession]
# The process session source. Tests swap it so tool writes join their transaction.
session_factory: SessionFactory = async_session_maker

_current_account: ContextVar[Account | None] = ContextVar("twiggy_mcp_account", default=None)


@asynccontextmanager
async def mcp_session() -> AsyncIterator[AsyncSession]:
    """One session per MCP operation, committed on success and rolled back on error.

    Why here: the middleware and every tool need sessions from one source, and this
    is the module both of them import, so neither has to reach into the other.
    """
    async with session_factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        else:
            await session.commit()


def authorization_header(scope: Scope) -> str | None:
    """Read the Authorization header straight from the ASGI scope, scheme included."""
    for name, value in scope.get("headers", ()):
        if name == b"authorization":
            return value.decode("latin-1")
    return None


async def resolve_account(authorization: str | None) -> Account:
    """Turn the bearer token into the caller's database row, or raise the one refusal.

    The session closes before the request is forwarded because a GET stream can stay
    open for minutes, and an open stream must not pin a database connection.
    """
    token = security.bearer_token(authorization)
    claims = security.decode_access_token(token)
    async with session_factory() as session:
        return await security.load_account(session, security.subject_id(claims))


class MCPAuthMiddleware:
    """Refuse every MCP request that does not carry a usable user bearer token."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        try:
            account = await resolve_account(authorization_header(scope))
        except IdentityInvalid:
            await self._reject(send, 401, UNAUTHORIZED_BODY)
            return
        # Why after the bearer check: an anonymous GET must get the same 401 as any
        # other request, so the method rule never becomes a way to probe the surface.
        if scope.get("method") == "GET":
            await self._reject(send, 405, METHOD_NOT_ALLOWED_BODY, allow=ALLOWED_METHODS)
            return
        # Starlette reads request.state from this same dict, so the tools see the
        # snapshot the middleware already paid for instead of loading it twice.
        scope.setdefault("state", {})["auth"] = account
        reset = _current_account.set(account)
        try:
            await self.app(scope, receive, send)
        finally:
            _current_account.reset(reset)

    @staticmethod
    async def _reject(
        send: Send,
        status: int,
        payload: dict[str, object],
        *,
        allow: str | None = None,
    ) -> None:
        """Answer with a status and a JSON-RPC shaped error body.

        The bearer challenge rides only on the 401: a 405 is about the method, not
        about the credential, so it must not invite the client to re-authenticate.
        """
        body = json.dumps(payload).encode()
        headers = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode()),
        ]
        if status == 401:
            headers.append((b"www-authenticate", WWW_AUTHENTICATE.encode()))
        if allow is not None:
            headers.append((b"allow", allow.encode()))
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": body})


def current_account(ctx: Context | None = None) -> Account:
    """The authenticated caller of this tool call, never a tool argument.

    Why two paths: over HTTP the middleware stores the account snapshot in the
    request state, while a test that calls a tool coroutine directly binds the
    context variable instead. A missing identity is a programming error.
    """
    request = getattr(getattr(ctx, "request_context", None), "request", None)
    if request is not None and isinstance(getattr(request.state, "auth", None), Account):
        return request.state.auth
    account = _current_account.get()
    if account is None:
        raise IdentityInvalid()
    return account


@contextmanager
def bound_account(account: Account) -> Iterator[None]:
    """Bind the caller for a direct tool call, mirroring what the middleware does."""
    reset = _current_account.set(account)
    try:
        yield
    finally:
        _current_account.reset(reset)
