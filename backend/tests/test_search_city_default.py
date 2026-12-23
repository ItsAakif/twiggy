"""The city default of search_restaurants: profile city when city is omitted.

Why this file exists: a live smoke run (2026-12-24) showed an omitted city
searching all six catalog cities at once, with simulated ETAs up to 2557 minutes,
and the model then picking a far restaurant that the distance guardrail refused.
The owner approved defaulting the search to the caller's profile city, so these
tests pin the three documented behaviours: the default applies, an explicit city
still wins, and a caller who has no usable profile city keeps the all cities
search. The last test proves the default over the real MCP transport, because the
tool description is what an external assistant reads and both transports must
agree.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import security
from app.mcp_server import tools
from app.mcp_server.auth import bound_account


def structured(result: Any) -> dict[str, Any]:
    """Read a tool result payload, which is always typed and never an exception."""
    assert result.isError is False, getattr(result, "content", None)
    assert result.structuredContent is not None
    return result.structuredContent


async def restaurant_ids_in_city(db_session: AsyncSession, city: str) -> set[str]:
    """The catalog's restaurant ids for one city, read straight from the table."""
    rows = await db_session.execute(
        text("SELECT id FROM restaurants WHERE city = :city"), {"city": city}
    )
    return {row.id for row in rows}


def cities_of(payload: dict[str, Any]) -> set[str]:
    """The distinct cities a search payload reached, which is what scope means."""
    return {hit["city"] for hit in payload["restaurants"]}


async def test_search_defaults_to_the_profile_city(
    seeded_db: None, db_session: AsyncSession, eval_user: Any, mcp_connect: Any
) -> None:
    """An omitted city searches the profile city only, restaurants and dishes alike."""
    user = await eval_user(diet="veg", city="Mumbai")
    expected = await restaurant_ids_in_city(db_session, "Mumbai")
    async with mcp_connect(headers=user["headers"]) as session:
        payload = structured(await session.call_tool("search_restaurants", {"limit": 30}))
    assert payload["ok"] is True
    assert payload["restaurants"]
    assert payload["dishes"]
    assert cities_of(payload) == {"Mumbai"}
    assert {dish["restaurant_id"] for dish in payload["dishes"]} <= expected


async def test_an_explicit_city_overrides_the_profile(
    seeded_db: None, db_session: AsyncSession, eval_user: Any, mcp_connect: Any
) -> None:
    """An explicit city is honoured even when it differs from the profile city."""
    user = await eval_user(diet="veg", city="Bengaluru")
    expected = await restaurant_ids_in_city(db_session, "Mumbai")
    async with mcp_connect(headers=user["headers"]) as session:
        payload = structured(
            await session.call_tool("search_restaurants", {"city": "Mumbai", "limit": 30})
        )
    assert payload["ok"] is True
    assert payload["restaurants"]
    assert cities_of(payload) == {"Mumbai"}
    assert {dish["restaurant_id"] for dish in payload["dishes"]} <= expected


async def test_a_profile_without_a_city_searches_every_city(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Any,
    mcp_session_source: None,
) -> None:
    """A blank profile city keeps the previous all cities behaviour.

    Why blank is reachable: user_profiles.city is NOT NULL but may be an empty
    string, and only the eval token endpoint rewrites a blank into the default
    centre, so this row is written directly the way an incomplete signup would.
    """
    user_id: uuid.UUID = await make_user({"city": "", "diet": "veg"})
    account = await security.load_account(db_session, user_id)
    with bound_account(account):
        result = await tools.search_restaurants(None, limit=30)
    assert result.ok is True
    assert result.restaurants
    assert len({hit.city for hit in result.restaurants}) > 1


async def test_an_unresolvable_profile_city_searches_every_city(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Any,
    mcp_session_source: None,
) -> None:
    """A profile city the catalog does not contain searches every city.

    Why: the stored city is the raw requested string, so filtering on it would
    return an empty result set instead of the search the caller had before.
    """
    user_id: uuid.UUID = await make_user({"city": "Atlantis", "diet": "veg"})
    account = await security.load_account(db_session, user_id)
    with bound_account(account):
        result = await tools.search_restaurants(None, limit=30)
    assert result.ok is True
    assert result.restaurants
    assert len({hit.city for hit in result.restaurants}) > 1
    assert account.city_resolution == "fallback"


async def test_the_city_default_applies_over_the_mcp_transport(
    seeded_db: None, db_session: AsyncSession, eval_user: Any, mcp_connect: Any
) -> None:
    """The wire path an external assistant uses gets the same default."""
    user = await eval_user(diet="nonveg", city="Chennai")
    expected = await restaurant_ids_in_city(db_session, "Chennai")
    async with mcp_connect(headers=user["headers"]) as session:
        payload = structured(await session.call_tool("search_restaurants", {}))
        described = await session.list_tools()
    search = next(tool for tool in described.tools if tool.name == "search_restaurants")
    assert "profile city" in (search.description or "")
    assert payload["ok"] is True
    assert cities_of(payload) == {"Chennai"}
    assert {dish["restaurant_id"] for dish in payload["dishes"]} <= expected
