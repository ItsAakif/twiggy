"""Bearer authentication tests for the MCP endpoint.

Why at the transport: an evaluator connects to /mcp with a token from the eval
endpoint, so the middleware is exercised with real requests and real tokens,
including a deleted, deactivated or forged identity.
"""

from __future__ import annotations

import uuid
from typing import Any

import httpx
import jwt
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import security
from app.core.config import get_settings

PROTOCOL_HEADERS = {
    "accept": "application/json, text/event-stream",
    "content-type": "application/json",
}
INITIALIZE_REQUEST = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-11-25",
        "capabilities": {},
        "clientInfo": {"name": "twiggy-tests", "version": "0"},
    },
}
UNAUTHORIZED_BODY = {
    "jsonrpc": "2.0",
    "id": None,
    "error": {"code": -32001, "message": "unauthorized"},
}
METHOD_NOT_ALLOWED_BODY = {
    "jsonrpc": "2.0",
    "id": None,
    "error": {"code": -32000, "message": "method not allowed"},
}


def structured(result: Any) -> dict[str, Any]:
    """Read a successful tool result's structured payload."""
    assert result.isError is False, result.content
    assert result.structuredContent is not None
    return result.structuredContent


def user_id_from(token: str) -> uuid.UUID:
    """Decode the caller id out of a token the tests themselves minted."""
    return security.subject_id(security.decode_access_token(token))


async def call_mcp(
    client: httpx.AsyncClient,
    headers: dict[str, str] | None,
    body: dict[str, Any] | None = None,
) -> httpx.Response:
    """Post one JSON-RPC message to the MCP endpoint through the ASGI app."""
    return await client.post("/mcp", json=body or INITIALIZE_REQUEST, headers={**PROTOCOL_HEADERS, **(headers or {})})


def assert_unauthorized(response: httpx.Response) -> None:
    """The one refusal every identity failure produces."""
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == 'Bearer realm="twiggy"'
    assert response.json() == UNAUTHORIZED_BODY


async def test_a_request_without_a_token_is_refused(
    seeded_db: None, client: httpx.AsyncClient, mcp_running: None
) -> None:
    assert_unauthorized(await call_mcp(client, None))


@pytest.mark.parametrize(
    "authorization",
    ["", "Bearer", "Bearer    ", "Basic dXNlcjpwYXNz", "Token abc", "Bearer not-a-token"],
)
async def test_a_malformed_authorization_header_is_refused(
    seeded_db: None,
    client: httpx.AsyncClient,
    mcp_running: None,
    authorization: str,
) -> None:
    headers = {"authorization": authorization} if authorization else {}
    assert_unauthorized(await call_mcp(client, headers))


async def test_an_expired_token_is_refused(
    seeded_db: None, client: httpx.AsyncClient, eval_user: Any, mcp_running: None
) -> None:
    user = await eval_user(diet="veg")
    expired = security.create_access_token(user_id_from(user["token"]), ttl_minutes=-5)
    assert_unauthorized(await call_mcp(client, {"authorization": f"Bearer {expired}"}))


async def test_a_token_of_the_wrong_type_is_refused(
    seeded_db: None, client: httpx.AsyncClient, eval_user: Any, mcp_running: None
) -> None:
    user = await eval_user(diet="veg")
    settings = get_settings()
    claims = security.decode_access_token(user["token"])
    claims["typ"] = "refresh"
    forged = jwt.encode(claims, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    assert_unauthorized(await call_mcp(client, {"authorization": f"Bearer {forged}"}))


async def test_a_token_for_a_deactivated_user_is_refused(
    seeded_db: None,
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    eval_user: Any,
    mcp_running: None,
) -> None:
    user = await eval_user(diet="veg")
    await db_session.execute(
        text("UPDATE users SET is_active = false WHERE id = :user_id"),
        {"user_id": user_id_from(user["token"])},
    )
    assert_unauthorized(await call_mcp(client, user["headers"]))


async def test_a_valid_token_runs_tools(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg")
    async with mcp_connect(headers=user["headers"]) as session:
        payload = structured(await session.call_tool("view_cart", {}))
    assert payload["ok"] is True
    assert payload["is_empty"] is True


async def test_two_users_have_isolated_carts(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    first = await eval_user(diet="veg")
    second = await eval_user(diet="veg")
    async with mcp_connect(headers=first["headers"]) as session:
        added = structured(await session.call_tool("add_to_cart", {"dish_id": "D0001"}))
    assert added["ok"] is True
    assert added["cart"]["item_count"] == 1
    async with mcp_connect(headers=second["headers"]) as session:
        viewed = structured(await session.call_tool("view_cart", {}))
    assert viewed["cart"]["item_count"] == 0
    assert viewed["is_empty"] is True


async def test_a_spoofed_user_id_argument_is_refused(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg")
    async with mcp_connect(headers=user["headers"]) as session:
        result = await session.call_tool("view_cart", {"user_id": str(uuid.uuid4())})
    assert result.isError is True
    assert "user_id" in result.content[0].text


async def test_identity_is_read_from_the_token_not_from_the_arguments(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    owner = await eval_user(diet="veg")
    other = await eval_user(diet="veg")
    async with mcp_connect(headers=owner["headers"]) as session:
        structured(await session.call_tool("add_to_cart", {"dish_id": "D0001"}))
    async with mcp_connect(headers=other["headers"]) as session:
        viewed = structured(await session.call_tool("view_cart", {}))
    assert viewed["cart"]["item_count"] == 0
    assert user_id_from(owner["token"]) != user_id_from(other["token"])


async def test_a_get_with_a_token_is_rejected_as_method_not_allowed(
    seeded_db: None, client: httpx.AsyncClient, eval_user: Any, mcp_running: None
) -> None:
    """A GET would open a standing stream, so the stateless transport answers 405."""
    user = await eval_user(diet="veg")
    response = await client.get("/mcp", headers={**PROTOCOL_HEADERS, **user["headers"]})
    assert response.status_code == 405
    assert response.headers["allow"] == "POST"
    assert "www-authenticate" not in response.headers
    assert response.json() == METHOD_NOT_ALLOWED_BODY


async def test_a_get_without_a_token_is_still_the_uniform_refusal(
    seeded_db: None, client: httpx.AsyncClient, mcp_running: None
) -> None:
    """The method rule must not become an unauthenticated way to probe the surface."""
    assert_unauthorized(await client.get("/mcp", headers=PROTOCOL_HEADERS))


async def test_a_delete_without_a_token_is_refused(
    seeded_db: None, client: httpx.AsyncClient, mcp_running: None
) -> None:
    assert_unauthorized(await client.delete("/mcp", headers=PROTOCOL_HEADERS))


async def test_a_delete_with_a_token_stays_with_the_transport(
    seeded_db: None, client: httpx.AsyncClient, eval_user: Any, mcp_running: None
) -> None:
    """No session id exists in stateless mode, so the SDK answers and we stay out of it."""
    user = await eval_user(diet="veg")
    response = await client.delete("/mcp", headers={**PROTOCOL_HEADERS, **user["headers"]})
    assert response.status_code == 405


async def test_a_post_still_works_after_the_method_rule(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg")
    async with mcp_connect(headers=user["headers"]) as session:
        listed = await session.list_tools()
    assert len(listed.tools) == 8
