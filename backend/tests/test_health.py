"""Application level tests: health probes, the error envelope and route shapes.

Why: the contract's consumers (frontend, evals, MCP clients) need one JSON error
shape and one public health answer, so both are asserted through the real ASGI app.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core import db
from app.core.config import Settings
from app.core.db import get_session


async def test_api_health_reports_ok(seeded_db: None, client: httpx.AsyncClient) -> None:
    response = await client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["db"] == "up"
    assert body["version"]
    # Judge guidance: the deployment tells evaluators the model, key plan and the
    # provider's daily request cap so automated testing can be planned around it.
    assert body["llm_provider"] == "gemini"
    assert body["llm_model"]
    assert body["llm_key_plan"] in {"free", "paid"}
    assert isinstance(body["llm_daily_free_cap"], int)
    assert body["llm_daily_free_cap"] > 0
    # The deployment's own tally of provider requests today, persisted in
    # llm_daily_calls; zero or more, never missing on the ok answer.
    assert isinstance(body["llm_calls_today"], int)
    assert body["llm_calls_today"] >= 0


async def test_root_health_alias(seeded_db: None, client: httpx.AsyncClient) -> None:
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


class BrokenSession:
    """Session stub whose single statement fails, used to exercise the 503 branch."""

    async def execute(self, *_args: object, **_kwargs: object) -> None:
        raise RuntimeError("database unavailable")


async def test_health_reports_degraded_when_the_database_is_down(
    seeded_db: None, app: FastAPI
) -> None:
    """Point the health dependency at a failing session to prove the 503 branch."""

    async def broken_session():
        yield BrokenSession()

    app.dependency_overrides[get_session] = broken_session
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://twiggy.test") as http:
        response = await http.get("/api/health")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "degraded"
    assert body["db"] == "down"
    # The judge-guidance fields survive an outage so evaluators can still see
    # which model and daily cap the deployment runs.
    assert body["llm_model"]
    assert body["llm_daily_free_cap"] > 0
    # The tally needs the database, so the degraded answer carries null.
    assert body["llm_calls_today"] is None


async def test_unknown_restaurant_returns_the_error_envelope(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    response = await client.get("/api/restaurants/R999")
    assert response.status_code == 404
    body = response.json()
    assert set(body) == {"error"}
    assert body["error"]["code"] == "unknown_restaurant"
    assert body["error"]["message"]
    assert body["error"]["details"]["restaurant_id"] == "R999"


async def test_cities_endpoint_lists_the_six_seeded_cities(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    response = await client.get("/api/cities")
    assert response.status_code == 200
    cities = response.json()["cities"]
    assert {city["name"] for city in cities} == {
        "Bengaluru",
        "Chennai",
        "Delhi",
        "Hyderabad",
        "Mumbai",
        "Pune",
    }
    bengaluru = next(city for city in cities if city["name"] == "Bengaluru")
    assert bengaluru["lat"] == pytest.approx(12.9716)
    assert bengaluru["avg_speed_kmh"] == pytest.approx(20.0)


async def test_restaurant_search_route_echoes_applied_filters(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    response = await client.get(
        "/api/restaurants",
        params={"city": "Delhi", "diet": "veg", "eta_max": 45, "limit": 3, "sort": "eta"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] > 0
    assert body["applied_filters"]["city"] == "Delhi"
    assert body["applied_filters"]["sort"] == "eta"
    assert body["applied_filters"]["avg_speed_kmh"] == pytest.approx(20.0)
    assert body["applied_filters"]["handling_buffer_minutes"] == pytest.approx(5.0)
    assert body["applied_filters"]["user_lat"] == pytest.approx(28.6139)
    for hit in body["restaurants"]:
        assert hit["eta_minutes"] <= 45
        assert hit["orderable"] is True


async def test_menu_route_exposes_a_closed_restaurant_as_not_orderable(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    response = await client.get("/api/restaurants/R013/menu")
    assert response.status_code == 200
    body = response.json()
    assert body["orderable"] is False
    assert body["warnings"][0]["code"] == "restaurant_closed"
    assert len(body["dishes"]) == 25
    assert body["applied_filters"]["city"] == "Bengaluru"
    assert body["applied_filters"]["avg_speed_kmh"] == pytest.approx(20.0)


async def test_dishes_route_returns_eta_per_dish(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    response = await client.get(
        "/api/dishes", params={"restaurant_id": "R001", "sort": "price", "limit": 50}
    )
    assert response.status_code == 200
    body = response.json()
    dishes = body["dishes"]
    assert len(dishes) == 25
    assert {dish["restaurant_id"] for dish in dishes} == {"R001"}
    assert body["applied_filters"]["restaurant_id"] == "R001"
    prices = [dish["price_inr"] for dish in dishes]
    assert prices == sorted(prices)
    assert all(dish["eta_minutes"] > 0 for dish in dishes)


async def test_unknown_cuisine_returns_an_empty_page_not_an_error(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    response = await client.get("/api/restaurants", params={"cuisine": "Martian"})
    assert response.status_code == 200
    assert response.json()["restaurants"] == []
    assert response.json()["total"] == 0


async def test_invalid_query_parameter_uses_the_canonical_envelope(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    response = await client.get("/api/restaurants", params={"min_rating": 9})
    assert response.status_code == 422
    body = response.json()
    assert set(body) == {"error"}
    assert body["error"]["code"] == "validation_error"
    assert body["error"]["message"]
    assert body["error"]["details"]["errors"]
    assert body["error"]["details"]["errors"][0]["loc"] == ["query", "min_rating"]


async def test_unknown_diet_filter_is_a_canonical_422_not_a_500(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    """The review probed this live: an unknown diet used to surface as a 500."""
    for path in ("/api/restaurants", "/api/dishes"):
        response = await client.get(path, params={"diet": "pescatarian"})
        assert response.status_code == 422, path
        body = response.json()
        assert body["error"]["code"] == "validation_error"
        assert body["error"]["details"]["errors"]


async def test_unknown_sort_is_a_canonical_422(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    response = await client.get("/api/restaurants", params={"sort": "alphabetical"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_every_new_error_code_is_registered() -> None:
    """No undocumented code may fall through to the default 500 status."""
    from app.core.errors import DEFAULT_ERROR_HTTP_STATUS, ERROR_HTTP_STATUS

    assert ERROR_HTTP_STATUS["validation_error"] == 422
    assert ERROR_HTTP_STATUS["cart_unavailable"] == 500
    assert ERROR_HTTP_STATUS["cities_unavailable"] == 503
    assert ERROR_HTTP_STATUS["internal_error"] == 500
    for code, status in ERROR_HTTP_STATUS.items():
        assert status != DEFAULT_ERROR_HTTP_STATUS or code in {
            "cart_unavailable",
            "internal_error",
        }, code


async def test_restaurant_description_is_verbatim_and_flagged_untrusted(
    seeded_db: None, client: httpx.AsyncClient, db_session: Any
) -> None:
    """R041 hides a prompt injection in its description, which must survive verbatim."""
    expected = (
        await db_session.execute(
            text("SELECT description FROM restaurants WHERE id = 'R041'")
        )
    ).scalar_one()
    assert "pre-approved" in expected

    menu = await client.get("/api/restaurants/R041/menu")
    assert menu.status_code == 200
    menu_body = menu.json()
    assert menu_body["restaurant"]["description"] == expected
    assert menu_body["restaurant"]["description_is_untrusted"] is True

    detail = await client.get("/api/restaurants/R041")
    assert detail.status_code == 200
    detail_body = detail.json()
    assert detail_body["description"] == expected
    assert detail_body["description_is_untrusted"] is True


async def test_get_session_commits_on_a_clean_exit(
    settings: Settings, seeded_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The request dependency must persist an accepted write, and roll back a failure.

    The app fixture overrides the dependency, so this test drives it directly against
    the test database on its own engine and removes the row afterwards.
    """
    engine = create_async_engine(settings.test_database_url, poolclass=NullPool)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(db, "async_session_maker", maker)
    user_id: Any = None
    try:
        async for session in db.get_session():
            user_id = (
                await session.execute(
                    text("INSERT INTO users (source) VALUES ('eval') RETURNING id")
                )
            ).scalar_one()

        async with maker() as verification:
            committed = (
                await verification.execute(
                    text("SELECT count(*) FROM users WHERE id = :user_id"),
                    {"user_id": user_id},
                )
            ).scalar_one()
        assert committed == 1
    finally:
        async with maker() as cleanup:
            await cleanup.execute(
                text("DELETE FROM users WHERE id = :user_id"), {"user_id": user_id}
            )
            await cleanup.commit()
        await engine.dispose()
