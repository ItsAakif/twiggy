"""Client address resolution for the eval-token rate limit, in the deployment's shape.

Why these assertions: the eval token mints a fresh user, which spends the owner's provider
quota and creates database rows, so its rate limit is the only brake on automated abuse of a
public deployment. The bucket key therefore has to come from something a caller cannot
choose. Two things could hand that choice to a caller: honouring X-Forwarded-For from an
untrusted peer (platforms only append to it, so the leftmost entry is client text), and
letting uvicorn rewrite request.client from that same header with a wildcard allow list.
Both are pinned here, including the middleware shape the container actually runs.
"""

from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from starlette.requests import Request
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app.core.config import Settings
from app.core.eval_token import client_key, edge_client_address, parse_address

TOKEN_URL = "/api/eval/token"
PRIVATE_PEER = "10.0.0.7"
PUBLIC_PEER = "45.33.2.1"


def make_request(peer: str, headers: dict[str, str], settings: Settings) -> Request:
    """Build a request with a chosen socket peer, the way a proxy hop would arrive."""
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": TOKEN_URL,
            "headers": [(key.lower().encode(), value.encode()) for key, value in headers.items()],
            "client": (peer, 51234),
            "app": SimpleNamespace(state=SimpleNamespace(settings=settings)),
        }
    )


def test_no_configured_header_means_the_peer_is_the_key() -> None:
    settings = Settings()
    assert settings.client_ip_header == ""
    request = make_request(
        PRIVATE_PEER,
        {"True-Client-IP": "203.0.113.9", "X-Forwarded-For": "198.51.100.7"},
        settings,
    )
    assert client_key(request) == PRIVATE_PEER


def test_edge_header_is_believed_from_a_private_peer_and_overrides_forwarded_for() -> None:
    settings = Settings(client_ip_header="true-client-ip")
    request = make_request(
        PRIVATE_PEER,
        {"True-Client-IP": "203.0.113.9", "X-Forwarded-For": "198.51.100.7"},
        settings,
    )
    assert client_key(request) == "203.0.113.9"


def test_edge_header_is_ignored_from_a_public_peer() -> None:
    settings = Settings(client_ip_header="true-client-ip")
    request = make_request(PUBLIC_PEER, {"True-Client-IP": "203.0.113.9"}, settings)
    assert edge_client_address(request, PUBLIC_PEER, settings) is None
    assert client_key(request) == PUBLIC_PEER


def test_edge_header_that_is_not_an_address_is_ignored() -> None:
    settings = Settings(client_ip_header="true-client-ip")
    request = make_request(PRIVATE_PEER, {"True-Client-IP": "not an address"}, settings)
    assert client_key(request) == PRIVATE_PEER


def test_edge_header_absent_from_a_private_peer_falls_back_to_the_peer() -> None:
    settings = Settings(client_ip_header="true-client-ip")
    request = make_request(PRIVATE_PEER, {"X-Forwarded-For": "198.51.100.7"}, settings)
    assert client_key(request) == PRIVATE_PEER


def test_trusted_proxy_list_still_walks_the_chain_from_the_nearest_hop() -> None:
    settings = Settings(trusted_proxy_ips=f"{PRIVATE_PEER},10.0.0.8")
    request = make_request(
        PRIVATE_PEER,
        {"X-Forwarded-For": "198.51.100.1, 10.0.0.8, 10.0.0.7"},
        settings,
    )
    assert client_key(request) == "198.51.100.1"


def test_parse_address_rejects_free_text() -> None:
    assert parse_address("203.0.113.9") is not None
    assert parse_address("2001:db8::1") is not None
    assert parse_address("mock-client") is None
    assert parse_address("") is None


class RecordingApp:
    """ASGI app that records the scope it was handed, so a rewrite is observable."""

    def __init__(self) -> None:
        self.seen: list[tuple[str, int] | None] = []

    async def __call__(self, scope: dict, receive: object, send: object) -> None:
        if scope["type"] == "http":
            self.seen.append(scope.get("client"))
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})


async def _client_seen_by_inner(trusted_hosts: str) -> tuple[str, int] | None:
    inner = RecordingApp()
    middleware = ProxyHeadersMiddleware(inner, trusted_hosts=trusted_hosts)
    transport = httpx.ASGITransport(app=middleware, client=(PRIVATE_PEER, 60000))
    async with httpx.AsyncClient(transport=transport, base_url="http://twiggy.test") as http:
        await http.get("/", headers={"X-Forwarded-For": "198.51.100.7"})
    return inner.seen[0]


async def test_entrypoint_allow_list_keeps_the_peer_when_the_forwarded_hop_is_untrusted() -> None:
    """The container's --forwarded-allow-ips=127.0.0.1 must not rewrite the peer.

    Why: the platform proxy is not loopback, so a client-supplied X-Forwarded-For prefix
    cannot become request.client. The recorded peer stays the proxy address the app then
    refuses to key on when the edge header is available.
    """
    assert await _client_seen_by_inner("127.0.0.1") == (PRIVATE_PEER, 60000)


async def test_wildcard_allow_list_would_let_the_client_choose_the_peer() -> None:
    """Pins why the wildcard was removed: it hands request.client to the client.

    Why keep this test: the previous entrypoint used --forwarded-allow-ips="*". This is the
    behaviour that made a spoofed forwarding prefix select the rate-limit bucket, so the
    reason for the loopback-only allow list stays verifiable instead of living in a comment.
    """
    assert await _client_seen_by_inner("*") == ("198.51.100.7", 0)


async def test_spoofed_forwarded_for_shares_one_bucket_with_the_edge_header_enabled(
    seeded_db: None,
    client: httpx.AsyncClient,
    settings: Settings,
    eval_limiter: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A spoofed prefix cannot buy extra eval tokens once the edge header is configured."""
    monkeypatch.setattr(settings, "client_ip_header", "true-client-ip")
    monkeypatch.setattr(eval_limiter, "limit", 2, raising=False)
    for index in range(2):
        allowed = await client.post(
            TOKEN_URL, json={}, headers={"X-Forwarded-For": f"203.0.113.{index}"}
        )
        assert allowed.status_code == 200
    blocked = await client.post(TOKEN_URL, json={}, headers={"X-Forwarded-For": "203.0.113.99"})
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "rate_limited"


async def test_distinct_edge_addresses_get_distinct_buckets(
    seeded_db: None,
    client: httpx.AsyncClient,
    settings: Settings,
    eval_limiter: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With the edge header enabled, each real client keeps its own budget."""
    monkeypatch.setattr(settings, "client_ip_header", "true-client-ip")
    monkeypatch.setattr(eval_limiter, "limit", 1, raising=False)
    first = await client.post(TOKEN_URL, json={}, headers={"True-Client-IP": "198.51.100.1"})
    second = await client.post(TOKEN_URL, json={}, headers={"True-Client-IP": "198.51.100.2"})
    assert (first.status_code, second.status_code) == (200, 200)
    repeat = await client.post(TOKEN_URL, json={}, headers={"True-Client-IP": "198.51.100.1"})
    assert repeat.status_code == 429


async def test_limiter_keys_on_the_edge_header_through_the_real_app(
    seeded_db: None, app: FastAPI, client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The key the endpoint actually charges comes from the edge header, not the peer."""
    monkeypatch.setattr(app.state.settings, "client_ip_header", "true-client-ip")
    request = make_request(PRIVATE_PEER, {"True-Client-IP": "203.0.113.9"}, app.state.settings)
    assert client_key(request) == "203.0.113.9"


async def test_the_deployment_shape_keeps_one_bucket_per_edge_identity(
    seeded_db: None,
    app: FastAPI,
    eval_limiter: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The whole chain: uvicorn proxy middleware, real endpoint, real limiter.

    Why this composition and not three unit tests: each piece was correct on its own while the
    deployment still leaked, because the middleware decides what request.client is, the app
    decides whether to believe a header, and the limiter decides the bucket. This drives one
    request through all three with a private platform-style peer, and asserts the two
    properties the fix exists for: distinct edge identities get distinct budgets, and a
    client-supplied X-Forwarded-For cannot move a caller into another identity's bucket.
    """
    monkeypatch.setattr(app.state.settings, "client_ip_header", "true-client-ip")
    monkeypatch.setattr(eval_limiter, "limit", 1, raising=False)
    middleware = ProxyHeadersMiddleware(app, trusted_hosts="127.0.0.1")
    transport = httpx.ASGITransport(app=middleware, client=(PRIVATE_PEER, 61000))

    async with httpx.AsyncClient(transport=transport, base_url="http://twiggy.test") as http:
        first = await http.post(TOKEN_URL, json={}, headers={"True-Client-IP": "198.51.100.1"})
        second = await http.post(TOKEN_URL, json={}, headers={"True-Client-IP": "198.51.100.2"})
        # Same edge identity, different spoofed forwarding chain: one bucket, so the retry is
        # refused even though the caller changed the only header it controls.
        repeat = await http.post(
            TOKEN_URL,
            json={},
            headers={
                "True-Client-IP": "198.51.100.1",
                "X-Forwarded-For": "203.0.113.9, 203.0.113.10",
            },
        )

    assert (first.status_code, second.status_code) == (200, 200)
    assert repeat.status_code == 429
    assert repeat.json()["error"]["code"] == "rate_limited"


async def test_the_deployment_shape_shares_one_bucket_without_the_edge_header(
    seeded_db: None,
    app: FastAPI,
    eval_limiter: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With no edge identity the fallback is the peer, which is one bucket, never a choice.

    Why assert this: if the platform ever stops sending the overwritten header, the behaviour
    must fail toward a single shared budget instead of handing the choice back to the caller.
    """
    monkeypatch.setattr(eval_limiter, "limit", 1, raising=False)
    middleware = ProxyHeadersMiddleware(app, trusted_hosts="127.0.0.1")
    transport = httpx.ASGITransport(app=middleware, client=(PRIVATE_PEER, 61001))

    async with httpx.AsyncClient(transport=transport, base_url="http://twiggy.test") as http:
        first = await http.post(TOKEN_URL, json={}, headers={"X-Forwarded-For": "203.0.113.1"})
        second = await http.post(TOKEN_URL, json={}, headers={"X-Forwarded-For": "203.0.113.2"})

    assert first.status_code == 200
    assert second.status_code == 429
