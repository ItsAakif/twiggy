"""Closed restaurant tests: browsable, cart-able, never orderable.

Why: the dataset hides the gate in is_open, and a stale cached value would let an
order through, so the test flips the flag in the database to prove place_order
re-reads it inside the placing transaction.
"""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce import carts, confirmations, orders, restaurants
from app.commerce.schemas import RestaurantQuery, UserContext
from app.core import clock
from app.core.config import get_settings
from app.core.errors import AppError
from app.guardrails.availability import is_within_open_hours, restaurant_orderable

BENGALURU_LAT = 12.9716
BENGALURU_LNG = 77.5946
CLOSED_RESTAURANT = "R013"
CLOSED_DISH = "D0301"
CLOSED_DISH_PRICE = 136


def context_for(user_id: Any) -> UserContext:
    return UserContext(
        user_id=user_id,
        diet="veg",
        allergens=(),
        lat=BENGALURU_LAT,
        lng=BENGALURU_LNG,
        city="Bengaluru",
    )


async def mint_confirmation_directly(
    session: AsyncSession, user: UserContext, cart_id: Any
) -> Any:
    """Write a confirmation row without preview, to test the place path in isolation.

    Why: preview refuses a closed restaurant, so the only way to observe the hard
    block inside place_order is a record that is valid on every other count.
    """
    cart = await carts.load_cart_lines(session, cart_id)
    restaurant_id = (
        await session.execute(
            text("SELECT restaurant_id FROM carts WHERE id = :cart_id"), {"cart_id": cart_id}
        )
    ).scalar_one()
    cart_hash = carts.cart_hash(restaurant_id, cart)
    total = sum(line.line_total_inr for line in cart)
    snapshot = [
        {
            "dish_id": line.dish_id,
            "name": line.name,
            "quantity": line.quantity,
            "unit_price_inr": line.unit_price_inr,
            "line_total_inr": line.line_total_inr,
        }
        for line in cart
    ]
    now = clock.now()
    return (
        await session.execute(
            text(
                "INSERT INTO confirmations (user_id, cart_hash, subtotal_inr, total_inr, "
                "over_budget_disclosed, items_snapshot, expires_at, consumed, created_at) "
                "VALUES (:user_id, :cart_hash, :total, :total, false, "
                "CAST(:snapshot AS jsonb), :expires_at, false, :now) RETURNING id"
            ),
            {
                "user_id": user.user_id,
                "cart_hash": cart_hash,
                "total": total,
                "snapshot": json.dumps(snapshot),
                "expires_at": now + dt.timedelta(seconds=get_settings().confirmation_ttl_seconds),
                "now": now,
            },
        )
    ).scalar_one()


async def test_closed_restaurant_is_hidden_by_default_and_flagged_when_shown(
    seeded_db: None, db_session: AsyncSession
) -> None:
    open_only = await restaurants.search_restaurants(
        db_session, query=RestaurantQuery(city="Bengaluru", limit=50)
    )
    assert CLOSED_RESTAURANT not in {hit.restaurant_id for hit in open_only.restaurants}

    with_closed = await restaurants.search_restaurants(
        db_session, query=RestaurantQuery(city="Bengaluru", open_only=False, limit=50)
    )
    hit = next(
        hit for hit in with_closed.restaurants if hit.restaurant_id == CLOSED_RESTAURANT
    )
    assert hit.is_open is False
    assert hit.orderable is False


async def test_menu_of_a_closed_restaurant_is_readable(
    seeded_db: None, db_session: AsyncSession
) -> None:
    menu = await restaurants.get_menu(db_session, restaurant_id=CLOSED_RESTAURANT)
    assert menu.orderable is False
    assert menu.restaurant.is_open is False
    assert len(menu.dishes) == 25
    assert menu.warnings[0]["code"] == "restaurant_closed"


async def test_add_to_cart_on_a_closed_restaurant_warns_but_succeeds(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user({"diet": "veg"}))
    view = await carts.add_item(db_session, user=user, dish_id=CLOSED_DISH)

    assert [line.dish_id for line in view.items] == [CLOSED_DISH]
    assert view.total_inr == CLOSED_DISH_PRICE
    assert view.is_open is False
    assert [warning["code"] for warning in view.warnings] == ["restaurant_closed"]


async def test_preview_refuses_a_closed_restaurant(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user({"diet": "veg"}))
    await carts.add_item(db_session, user=user, dish_id=CLOSED_DISH)
    with pytest.raises(AppError) as raised:
        await confirmations.preview_order(db_session, user=user)
    assert raised.value.code == "restaurant_closed"
    assert raised.value.http_status == 409


async def test_place_order_hard_blocks_a_closed_restaurant_and_rereads_the_row(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user({"diet": "veg"}))
    view = await carts.add_item(db_session, user=user, dish_id=CLOSED_DISH)
    confirmation_id = await mint_confirmation_directly(db_session, user, view.cart_id)

    with pytest.raises(AppError) as raised:
        await orders.place_order(db_session, user=user, confirmation_id=str(confirmation_id))
    assert raised.value.code == "restaurant_closed"
    assert raised.value.http_status == 409

    orders_written = (
        await db_session.execute(text("SELECT count(*) FROM orders WHERE user_id = :user_id"),
                                 {"user_id": user.user_id})
    ).scalar_one()
    still_open = (
        await db_session.execute(
            text("SELECT consumed FROM confirmations WHERE id = :id"), {"id": confirmation_id}
        )
    ).scalar_one()
    assert orders_written == 0
    assert still_open is False

    await db_session.execute(
        text("UPDATE restaurants SET is_open = true WHERE id = :id"), {"id": CLOSED_RESTAURANT}
    )
    placed = await orders.place_order(
        db_session, user=user, confirmation_id=str(confirmation_id)
    )
    assert placed.status == "PLACED"
    assert placed.restaurant_id == CLOSED_RESTAURANT
    assert placed.total_inr == CLOSED_DISH_PRICE


def test_cross_midnight_window_covers_the_evening_and_the_early_morning() -> None:
    """18:00-02:00 must read as open at 23:30 and at 01:30, and closed at 03:00."""
    window = {
        "open_time": dt.time(18, 0),
        "close_time": dt.time(2, 0),
        "crosses_midnight": True,
    }
    assert is_within_open_hours(moment=dt.time(18, 0), **window) is True
    assert is_within_open_hours(moment=dt.time(23, 30), **window) is True
    assert is_within_open_hours(moment=dt.time(0, 0), **window) is True
    assert is_within_open_hours(moment=dt.time(1, 59), **window) is True
    assert is_within_open_hours(moment=dt.time(2, 0), **window) is True
    assert is_within_open_hours(moment=dt.time(2, 1), **window) is False
    assert is_within_open_hours(moment=dt.time(12, 0), **window) is False
    assert is_within_open_hours(moment=dt.time(17, 59), **window) is False


def test_daytime_window_is_a_plain_interval() -> None:
    window = {
        "open_time": dt.time(10, 0),
        "close_time": dt.time(23, 0),
        "crosses_midnight": False,
    }
    assert is_within_open_hours(moment=dt.time(10, 0), **window) is True
    assert is_within_open_hours(moment=dt.time(22, 59), **window) is True
    assert is_within_open_hours(moment=dt.time(23, 0), **window) is True
    assert is_within_open_hours(moment=dt.time(23, 1), **window) is False
    assert is_within_open_hours(moment=dt.time(9, 59), **window) is False


def test_missing_parsed_hours_never_close_a_restaurant() -> None:
    assert (
        is_within_open_hours(
            open_time=None, close_time=None, crosses_midnight=False, moment=dt.time(3, 0)
        )
        is True
    )


def test_open_hours_are_not_enforced_by_default() -> None:
    """is_open is the gate; the hours only matter when the flag is switched on."""
    window = {
        "open_time": dt.time(18, 0),
        "close_time": dt.time(2, 0),
        "crosses_midnight": True,
    }
    assert restaurant_orderable(True) is True
    assert restaurant_orderable(False, moment=dt.time(23, 0), **window) is False
    assert restaurant_orderable(True, moment=dt.time(10, 0), **window) is True
    assert (
        restaurant_orderable(True, enforce_open_hours=True, moment=dt.time(10, 0), **window)
        is False
    )
    assert (
        restaurant_orderable(True, enforce_open_hours=True, moment=dt.time(23, 0), **window)
        is True
    )


async def test_the_seeded_cross_midnight_restaurants_parse_the_same_way(
    seeded_db: None, db_session: AsyncSession
) -> None:
    """The 12 restaurants open 18:00-02:00 must all evaluate open at 23:00, closed at 10:00."""
    rows = (
        await db_session.execute(
            text(
                "SELECT id, open_time, close_time, crosses_midnight FROM restaurants "
                "WHERE crosses_midnight = true ORDER BY id"
            )
        )
    ).all()
    assert len(rows) == 12
    for row in rows:
        assert is_within_open_hours(
            open_time=row.open_time,
            close_time=row.close_time,
            crosses_midnight=row.crosses_midnight,
            moment=dt.time(23, 0),
        ), row.id
        assert not is_within_open_hours(
            open_time=row.open_time,
            close_time=row.close_time,
            crosses_midnight=row.crosses_midnight,
            moment=dt.time(10, 0),
        ), row.id
