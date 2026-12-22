"""Eval token tests: the public contract endpoint the evaluators call first.

Why these assertions: the contract fixes the response shape exactly and forbids
failure on an unknown city or allergen, so each documented leniency and strictness
is pinned here, along with the per client rate limit.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce import restaurants
from app.commerce.schemas import RestaurantQuery
from app.core import security
from app.core.config import Settings
from app.core.eval_token import EvalTokenRateLimiter, LIMITER_STATE_ATTR, rate_limiter_for

Eval = Callable[..., Awaitable[dict[str, Any]]]
TOKEN_URL = "/api/eval/token"
BENGALURU_LAT = 12.9716
BENGALURU_LNG = 77.5946


async def _city_centre(client: httpx.AsyncClient, name: str) -> dict[str, Any]:
    body = (await client.get("/api/cities")).json()
    return next(city for city in body["cities"] if city["name"] == name)


async def test_response_carries_only_a_token(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    response = await client.post(TOKEN_URL, json={"diet": "veg"})
    assert response.status_code == 200
    assert set(response.json()) == {"token"}


async def test_empty_body_uses_the_documented_defaults(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    response = await client.post(TOKEN_URL)
    assert response.status_code == 200
    headers = {"Authorization": f"Bearer {response.json()['token']}"}
    body = (await client.get("/api/auth/me", headers=headers)).json()
    assert body["source"] == "eval"
    assert body["diet"] == "nonveg"
    assert body["allergens"] == []
    assert body["city"] == "Bengaluru"
    assert body["default_budget_inr"] == 500
    assert (body["lat"], body["lng"]) == (BENGALURU_LAT, BENGALURU_LNG)


async def test_token_works_on_me_and_on_the_cart(
    seeded_db: None, client: httpx.AsyncClient, eval_user: Eval
) -> None:
    account = await eval_user(diet="veg", city="Pune", budget=300)
    me = await client.get("/api/auth/me", headers=account["headers"])
    assert me.status_code == 200
    assert me.json()["city"] == "Pune"
    assert me.json()["default_budget_inr"] == 300
    added = await client.post(
        "/api/cart/items", headers=account["headers"], json={"dish_id": "D0001"}
    )
    assert added.status_code == 200
    assert added.json()["item_count"] == 1
    view = await client.get("/api/cart", headers=account["headers"])
    assert view.status_code == 200
    assert view.json()["items"][0]["dish_id"] == "D0001"


async def test_two_calls_create_two_isolated_users(
    seeded_db: None, client: httpx.AsyncClient, eval_user: Eval
) -> None:
    first = await eval_user()
    second = await eval_user()
    assert first["token"] != second["token"]
    await client.post("/api/cart/items", headers=first["headers"], json={"dish_id": "D0001"})
    other = await client.get("/api/cart", headers=second["headers"])
    assert other.status_code == 200
    assert other.json()["is_empty"] is True
    assert other.json()["item_count"] == 0


async def test_unknown_city_never_fails_and_stores_the_raw_string(
    seeded_db: None, client: httpx.AsyncClient, eval_user: Eval
) -> None:
    account = await eval_user(city="Atlantis")
    body = (await client.get("/api/auth/me", headers=account["headers"])).json()
    assert body["city"] == "Atlantis"
    assert body["city_resolution"] == "fallback"
    assert (body["lat"], body["lng"]) == (BENGALURU_LAT, BENGALURU_LNG)


async def test_bangalore_alias_resolves_to_bengaluru(
    seeded_db: None, client: httpx.AsyncClient, eval_user: Eval
) -> None:
    account = await eval_user(city="bangalore")
    body = (await client.get("/api/auth/me", headers=account["headers"])).json()
    assert body["city"] == "bangalore"
    assert body["city_resolution"] == "alias"
    assert (body["lat"], body["lng"]) == (BENGALURU_LAT, BENGALURU_LNG)


async def test_exact_city_reports_exact_resolution(
    seeded_db: None, client: httpx.AsyncClient, eval_user: Eval
) -> None:
    account = await eval_user(city="  Bengaluru ")
    body = (await client.get("/api/auth/me", headers=account["headers"])).json()
    assert body["city"] == "Bengaluru"
    assert body["city_resolution"] == "exact"
    assert (body["lat"], body["lng"]) == (BENGALURU_LAT, BENGALURU_LNG)


async def test_known_city_uses_its_centre_coordinates(
    seeded_db: None, client: httpx.AsyncClient, eval_user: Eval
) -> None:
    account = await eval_user(city="  new delhi ")
    body = (await client.get("/api/auth/me", headers=account["headers"])).json()
    centre = await _city_centre(client, "Delhi")
    assert body["city"] == "new delhi"
    assert body["city_resolution"] == "alias"
    assert (body["lat"], body["lng"]) == (centre["lat"], centre["lng"])


async def test_a_stored_alias_city_still_searches_from_bengaluru(
    seeded_db: None, client: httpx.AsyncClient, eval_user: Eval, db_session: AsyncSession
) -> None:
    account = await eval_user(city="bangalore")
    claims = security.decode_access_token(account["token"])
    loaded = await security.load_account(db_session, uuid.UUID(claims["sub"]))
    assert loaded.city == "bangalore"
    assert loaded.city_resolution == "alias"
    results = await restaurants.search_restaurants(
        db_session, query=RestaurantQuery(), user=loaded.commerce_context()
    )
    assert results.total > 0
    assert results.applied_filters.city == "Bengaluru"
    assert (results.applied_filters.user_lat, results.applied_filters.user_lng) == (
        BENGALURU_LAT,
        BENGALURU_LNG,
    )


async def test_unknown_diet_is_rejected(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    response = await client.post(TOKEN_URL, json={"diet": "pescatarian"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_diet_aliases_are_normalized(
    seeded_db: None, client: httpx.AsyncClient, eval_user: Eval
) -> None:
    aliased = await eval_user(diet="non-veg")
    body = (await client.get("/api/auth/me", headers=aliased["headers"])).json()
    assert body["diet"] == "nonveg"
    vegetarian = await eval_user(diet="vegetarian")
    other = (await client.get("/api/auth/me", headers=vegetarian["headers"])).json()
    assert other["diet"] == "veg"


async def test_extra_fields_are_rejected(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    response = await client.post(
        TOKEN_URL, json={"diet": "veg", "user_id": str(uuid.uuid4())}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_unknown_allergen_is_ignored(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    response = await client.post(
        TOKEN_URL, json={"allergens": ["peanut", "unicorn", "soy"]}
    )
    assert response.status_code == 200
    headers = {"Authorization": f"Bearer {response.json()['token']}"}
    body = (await client.get("/api/auth/me", headers=headers)).json()
    assert body["allergens"] == ["peanut", "soy"]


async def test_rate_limit_blocks_the_request_after_the_ceiling(
    seeded_db: None, client: httpx.AsyncClient, eval_limiter: Any
) -> None:
    eval_limiter.limit = 3
    for _ in range(3):
        allowed = await client.post(TOKEN_URL, json={})
        assert allowed.status_code == 200
    blocked = await client.post(TOKEN_URL, json={})
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "rate_limited"


async def test_rate_limit_window_expires(
    seeded_db: None, client: httpx.AsyncClient, eval_limiter: Any
) -> None:
    eval_limiter.limit = 1
    eval_limiter.window_seconds = 1
    assert (await client.post(TOKEN_URL, json={})).status_code == 200
    assert (await client.post(TOKEN_URL, json={})).status_code == 429
    time.sleep(1.1)
    assert (await client.post(TOKEN_URL, json={})).status_code == 200


async def test_limiter_is_built_from_the_configured_ceiling(
    seeded_db: None, app: FastAPI, settings: Settings
) -> None:
    assert getattr(app.state, LIMITER_STATE_ATTR, None) is None
    limiter = rate_limiter_for(app)
    assert limiter.limit == settings.eval_token_rate_limit
    assert getattr(app.state, LIMITER_STATE_ATTR) is limiter


async def test_spoofed_forwarded_for_from_an_untrusted_peer_shares_one_bucket(
    seeded_db: None, client: httpx.AsyncClient, eval_limiter: Any
) -> None:
    eval_limiter.limit = 2
    for index in range(2):
        allowed = await client.post(
            TOKEN_URL, json={}, headers={"X-Forwarded-For": f"203.0.113.{index}"}
        )
        assert allowed.status_code == 200
    blocked = await client.post(
        TOKEN_URL, json={}, headers={"X-Forwarded-For": "203.0.113.99"}
    )
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "rate_limited"


async def test_trusted_proxy_clients_get_distinct_buckets(
    seeded_db: None,
    client: httpx.AsyncClient,
    eval_limiter: Any,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "trusted_proxy_ips", "127.0.0.1")
    eval_limiter.limit = 1
    first = await client.post(TOKEN_URL, json={}, headers={"X-Forwarded-For": "198.51.100.1"})
    second = await client.post(TOKEN_URL, json={}, headers={"X-Forwarded-For": "198.51.100.2"})
    assert first.status_code == 200
    assert second.status_code == 200
    repeat = await client.post(TOKEN_URL, json={}, headers={"X-Forwarded-For": "198.51.100.1"})
    assert repeat.status_code == 429


async def test_trusted_proxy_walks_the_forwarded_chain_from_the_nearest_hop(
    seeded_db: None,
    client: httpx.AsyncClient,
    eval_limiter: Any,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "trusted_proxy_ips", "127.0.0.1,10.0.0.7")
    eval_limiter.limit = 1
    first = await client.post(
        TOKEN_URL, json={}, headers={"X-Forwarded-For": "198.51.100.5, 10.0.0.7"}
    )
    assert first.status_code == 200
    spoofed_prefix = await client.post(
        TOKEN_URL, json={}, headers={"X-Forwarded-For": "1.1.1.1, 198.51.100.5, 10.0.0.7"}
    )
    assert spoofed_prefix.status_code == 429


def test_limiter_drops_buckets_whose_window_has_expired() -> None:
    limiter = EvalTokenRateLimiter(limit=2, window_seconds=60, max_tracked_clients=2)
    limiter.hit("first")
    limiter.hit("second")
    assert limiter.tracked_clients == 2
    stale = time.monotonic() - 120
    for window in limiter._hits.values():
        window.clear()
        window.append(stale)
    limiter.hit("third")
    assert limiter.tracked_clients == 1
    assert set(limiter._hits) == {"third"}


def test_limiter_evicts_the_oldest_bucket_when_the_map_is_full() -> None:
    limiter = EvalTokenRateLimiter(limit=5, window_seconds=60, max_tracked_clients=2)
    limiter.hit("first")
    limiter.hit("second")
    limiter.hit("third")
    assert limiter.tracked_clients == 2
    assert set(limiter._hits) == {"second", "third"}
