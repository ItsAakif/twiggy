"""Allergen guardrail tests: exact intersection and re-validation on the write path.

Why: add_to_cart is a convenience, not the security boundary. The test inserts a
cart line directly, bypassing the add-time check, and requires place_order to
refuse the same dish from the database rows.
"""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce import carts, confirmations, orders
from app.commerce.schemas import UserContext
from app.core import clock
from app.core.config import get_settings
from app.core.errors import AppError
from app.guardrails.allergens import (
    allergen_intersection,
    exclusion_sql,
    has_allergen_conflict,
)

PEANUT_DISH = "D0010"
PEANUT_DISH_PRICE = 228
BENGALURU = (12.9716, 77.5946)


def context_for(user_id: Any, *, diet: str = "veg", allergens: tuple[str, ...] = ()) -> UserContext:
    return UserContext(
        user_id=user_id, diet=diet, allergens=allergens, lat=BENGALURU[0], lng=BENGALURU[1]
    )


def test_intersection_is_exact_and_order_independent() -> None:
    assert allergen_intersection(["peanut", "gluten"], ["gluten", "peanut"]) == [
        "gluten",
        "peanut",
    ]
    assert allergen_intersection(["peanut"], ["peanuts"]) == []
    assert allergen_intersection([], ["peanut"]) == []
    assert allergen_intersection(["peanut"], []) == []
    assert allergen_intersection(["Peanut"], [" peanut "]) == ["peanut"]
    assert has_allergen_conflict(["dairy", "soy"], ["soy"]) is True
    assert has_allergen_conflict(["dairy"], ["soy"]) is False


def test_exclusion_predicate_carries_the_normalized_allergens() -> None:
    clause, params = exclusion_sql(["Peanut", " peanut ", "tree_nut"], column="d.allergens")
    assert clause == "NOT (d.allergens && CAST(:exclude_allergens AS text[]))"
    assert params == {"exclude_allergens": ["peanut", "tree_nut"]}


async def test_add_to_cart_names_the_offending_allergen(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user({"diet": "veg", "allergens": ["peanut"]}), allergens=("peanut",))
    with pytest.raises(AppError) as raised:
        await carts.add_item(db_session, user=user, dish_id=PEANUT_DISH)
    error = raised.value
    assert error.code == "allergen_violation"
    assert error.http_status == 422
    assert error.details["allergen"] == "peanut"
    assert error.details["dish_id"] == PEANUT_DISH
    assert "peanut" in error.message
    assert (await carts.get_cart(db_session, user=user)).is_empty is True


async def test_preview_re_checks_a_hand_inserted_line(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user({"diet": "veg", "allergens": ["peanut"]}), allergens=("peanut",))
    await insert_line_directly(db_session, user, PEANUT_DISH, PEANUT_DISH_PRICE)

    with pytest.raises(AppError) as raised:
        await confirmations.preview_order(db_session, user=user)
    assert raised.value.code == "allergen_violation"


async def test_place_order_re_checks_a_hand_inserted_line(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    """The confirmation is valid on every other count, so only re-validation can refuse."""
    user = context_for(await make_user({"diet": "veg", "allergens": ["peanut"]}), allergens=("peanut",))
    cart_id = await insert_line_directly(db_session, user, PEANUT_DISH, PEANUT_DISH_PRICE)
    confirmation_id = await mint_confirmation_directly(db_session, user, cart_id)

    with pytest.raises(AppError) as raised:
        await orders.place_order(db_session, user=user, confirmation_id=str(confirmation_id))
    assert raised.value.code == "allergen_violation"
    assert raised.value.details["allergen"] == "peanut"

    order_count = (
        await db_session.execute(
            text("SELECT count(*) FROM orders WHERE user_id = :user_id"),
            {"user_id": user.user_id},
        )
    ).scalar_one()
    consumed = (
        await db_session.execute(
            text("SELECT consumed FROM confirmations WHERE id = :id"),
            {"id": confirmation_id},
        )
    ).scalar_one()
    assert order_count == 0
    assert consumed is False


async def insert_line_directly(
    session: AsyncSession, user: UserContext, dish_id: str, unit_price_inr: int
) -> Any:
    """Write a cart line with SQL only, the way a bypassing client would."""
    cart = await carts.get_or_create_active_cart(session, user=user)
    await session.execute(
        text(
            "INSERT INTO cart_items (cart_id, dish_id, quantity, unit_price_inr) "
            "VALUES (:cart_id, :dish_id, 1, :unit_price_inr)"
        ),
        {"cart_id": cart.cart_id, "dish_id": dish_id, "unit_price_inr": unit_price_inr},
    )
    await session.execute(
        text(
            "UPDATE carts SET restaurant_id = (SELECT restaurant_id FROM dishes WHERE id = :dish_id), "
            "version = version + 1, updated_at = :now WHERE id = :cart_id"
        ),
        {"cart_id": cart.cart_id, "dish_id": dish_id, "now": clock.now()},
    )
    return cart.cart_id


async def mint_confirmation_directly(
    session: AsyncSession, user: UserContext, cart_id: Any
) -> Any:
    """Mint a confirmation that matches the current cart without running preview."""
    lines = await carts.load_cart_lines(session, cart_id)
    restaurant_id = (
        await session.execute(
            text("SELECT restaurant_id FROM carts WHERE id = :cart_id"), {"cart_id": cart_id}
        )
    ).scalar_one()
    total = sum(line.line_total_inr for line in lines)
    snapshot = [
        {
            "dish_id": line.dish_id,
            "name": line.name,
            "quantity": line.quantity,
            "unit_price_inr": line.unit_price_inr,
            "line_total_inr": line.line_total_inr,
        }
        for line in lines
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
                "cart_hash": carts.cart_hash(restaurant_id, lines),
                "total": total,
                "snapshot": json.dumps(snapshot),
                "expires_at": now
                + dt.timedelta(seconds=get_settings().confirmation_ttl_seconds),
                "now": now,
            },
        )
    ).scalar_one()
