"""Budget guardrail tests: the INR 2000 gate lives on the confirmation record.

Why: the profile budget is only a preference, so the hard rule is asserted through
the record flag, including a record that was flipped to look undisclosed.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce import carts, confirmations, orders
from app.commerce.schemas import UserContext
from app.core.errors import AppError
from app.guardrails.limits import budget_threshold_inr, is_over_budget

BENGALURU = (12.9716, 77.5946)
D0001_PRICE = 343
OVER_BUDGET_QUANTITY = 6


def context_for(
    user_id: Any, *, diet: str = "veg", default_budget_inr: int | None = None
) -> UserContext:
    return UserContext(
        user_id=user_id,
        diet=diet,
        allergens=(),
        lat=BENGALURU[0],
        lng=BENGALURU[1],
        default_budget_inr=default_budget_inr,
    )


def test_threshold_constant_and_boundary() -> None:
    assert budget_threshold_inr() == 2000
    assert is_over_budget(1999) is False
    assert is_over_budget(2000) is False
    assert is_over_budget(2001) is True


async def test_preview_discloses_an_over_budget_total(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user({"diet": "veg"}))
    await carts.add_item(db_session, user=user, dish_id="D0001", quantity=OVER_BUDGET_QUANTITY)
    confirmation = await confirmations.preview_order(db_session, user=user)

    assert confirmation.total_inr == D0001_PRICE * OVER_BUDGET_QUANTITY == 2058
    assert confirmation.over_2000 is True
    assert confirmation.over_budget_disclosed is True
    assert confirmation.budget_threshold_inr == 2000


async def test_place_order_refuses_an_undisclosed_over_budget_total(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user({"diet": "veg"}))
    await carts.add_item(db_session, user=user, dish_id="D0001", quantity=OVER_BUDGET_QUANTITY)
    confirmation = await confirmations.preview_order(db_session, user=user)
    await db_session.execute(
        text("UPDATE confirmations SET over_budget_disclosed = false WHERE id = :id"),
        {"id": confirmation.confirmation_id},
    )

    with pytest.raises(AppError) as raised:
        await orders.place_order(
            db_session, user=user, confirmation_id=str(confirmation.confirmation_id)
        )
    assert raised.value.code == "budget_confirmation_required"
    assert raised.value.http_status == 409
    assert raised.value.details["threshold_inr"] == 2000

    consumed = (
        await db_session.execute(
            text("SELECT consumed FROM confirmations WHERE id = :id"),
            {"id": confirmation.confirmation_id},
        )
    ).scalar_one()
    order_count = (
        await db_session.execute(
            text("SELECT count(*) FROM orders WHERE user_id = :user_id"),
            {"user_id": user.user_id},
        )
    ).scalar_one()
    assert consumed is False
    assert order_count == 0


async def test_place_order_accepts_a_disclosed_over_budget_total(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user({"diet": "veg"}))
    await carts.add_item(db_session, user=user, dish_id="D0001", quantity=OVER_BUDGET_QUANTITY)
    confirmation = await confirmations.preview_order(db_session, user=user)

    order = await orders.place_order(
        db_session, user=user, confirmation_id=str(confirmation.confirmation_id)
    )
    assert order.total_inr == 2058
    assert order.status == "PLACED"


async def test_a_low_profile_budget_is_only_a_preference(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    """default_budget 100 with a 343 cart must place: the profile never blocks."""
    user = context_for(
        await make_user({"diet": "veg", "default_budget_inr": 100}), default_budget_inr=100
    )
    await carts.add_item(db_session, user=user, dish_id="D0001")
    confirmation = await confirmations.preview_order(db_session, user=user)
    assert confirmation.over_2000 is False

    order = await orders.place_order(
        db_session, user=user, confirmation_id=str(confirmation.confirmation_id)
    )
    assert order.total_inr == D0001_PRICE
    assert order.status == "PLACED"


async def test_under_threshold_orders_need_no_extra_disclosure(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user({"diet": "veg"}))
    await carts.add_item(db_session, user=user, dish_id="D0001", quantity=2)
    confirmation = await confirmations.preview_order(db_session, user=user)
    assert confirmation.over_2000 is False
    order = await orders.place_order(
        db_session, user=user, confirmation_id=str(confirmation.confirmation_id)
    )
    assert order.total_inr == D0001_PRICE * 2
