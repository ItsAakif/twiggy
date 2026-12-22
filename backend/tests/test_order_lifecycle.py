"""Order lifecycle tests: placement, the lazy simulator, tracking and cancellation.

Why: the lifecycle is a stored schedule plus a pure resolver, so time travel in
tests proves the promises (status, cancellable window, snapshots) hold without a
background job.
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce import carts, confirmations, orders, simulator
from app.commerce.eta import haversine_km
from app.commerce.schemas import OrderView, UserContext
from app.core.errors import AppError

BENGALURU_LAT = 12.9716
BENGALURU_LNG = 77.5946
R001_ETA_MINUTES = 40


def context_for(user_id: Any, *, diet: str = "veg") -> UserContext:
    return UserContext(
        user_id=user_id,
        diet=diet,
        allergens=(),
        lat=BENGALURU_LAT,
        lng=BENGALURU_LNG,
        city="Bengaluru",
        address_line="12 Residency Road, Bengaluru",
    )


async def place_d0001(
    session: AsyncSession, user: UserContext, *, quantity: int = 1
) -> OrderView:
    """Add D0001, preview and place, the exact sequence an assistant performs."""
    await carts.add_item(session, user=user, dish_id="D0001", quantity=quantity)
    confirmation = await confirmations.preview_order(session, user=user)
    return await orders.place_order(
        session, user=user, confirmation_id=str(confirmation.confirmation_id)
    )


def minutes_between(start: dt.datetime, end: dt.datetime) -> float:
    return (end - start).total_seconds() / 60.0


async def test_place_order_returns_placed_status_and_a_monotonic_schedule(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
    frozen_clock: Any,
) -> None:
    user = context_for(await make_user({"diet": "veg"}))
    order = await place_d0001(db_session, user)

    assert order.status == "PLACED"
    assert order.cancellable is True
    assert order.is_terminal is False
    assert order.eta_minutes == R001_ETA_MINUTES
    assert order.total_inr == 343
    assert order.restaurant_id == "R001"
    assert order.delivery_address == "12 Residency Road, Bengaluru"

    schedule = order.schedule
    assert schedule.placed_at == frozen_clock.now()
    assert schedule.placed_at <= schedule.accepted_at <= schedule.preparing_at
    assert schedule.preparing_at <= schedule.out_for_delivery_at <= schedule.delivered_at
    assert minutes_between(schedule.placed_at, schedule.accepted_at) == pytest.approx(2.0)
    assert minutes_between(schedule.placed_at, schedule.preparing_at) == pytest.approx(5.0)
    assert order.promised_by == schedule.delivered_at


async def test_status_advances_through_every_boundary(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
    frozen_clock: Any,
) -> None:
    user = context_for(await make_user({"diet": "veg"}))
    order = await place_d0001(db_session, user)
    schedule = order.schedule

    just_before = (
        schedule.accepted_at - schedule.placed_at
    ) - dt.timedelta(seconds=1)
    frozen_clock.advance(seconds=just_before.total_seconds())
    assert (await orders.track_order(db_session, user=user, order_id=order.order_id)).status == "PLACED"

    frozen_clock.set(schedule.accepted_at)
    assert (await orders.track_order(db_session, user=user, order_id=order.order_id)).status == "ACCEPTED"

    frozen_clock.set(schedule.preparing_at)
    tracking = await orders.track_order(db_session, user=user, order_id=order.order_id)
    assert tracking.status == "PREPARING"
    assert tracking.cancellable is True

    frozen_clock.set(schedule.out_for_delivery_at)
    tracking = await orders.track_order(db_session, user=user, order_id=order.order_id)
    assert tracking.status == "OUT_FOR_DELIVERY"
    assert tracking.cancellable is False

    frozen_clock.set(schedule.delivered_at)
    tracking = await orders.track_order(db_session, user=user, order_id=order.order_id)
    assert tracking.status == "DELIVERED"
    assert tracking.is_terminal is True
    assert tracking.eta_minutes_remaining == 0


async def test_delivered_is_terminal_after_a_large_advance(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
    frozen_clock: Any,
) -> None:
    user = context_for(await make_user({"diet": "veg"}))
    order = await place_d0001(db_session, user)
    frozen_clock.advance(minutes=60 * 24 * 30)
    tracked = await orders.track_order(db_session, user=user, order_id=order.order_id)
    assert tracked.status == "DELIVERED"
    assert tracked.is_terminal is True
    assert tracked.cancellable is False


async def test_order_items_store_complete_snapshots(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user({"diet": "jain"}))
    await carts.add_item(db_session, user=user, dish_id="D0010", quantity=2)
    confirmation = await confirmations.preview_order(db_session, user=user)
    order = await orders.place_order(
        db_session, user=user, confirmation_id=str(confirmation.confirmation_id)
    )

    assert order.item_count == 2
    item = order.items[0]
    assert item.dish_id == "D0010"
    assert item.name == "Lemon Rice (Regular)"
    assert item.veg_type == "veg"
    assert item.jain_friendly is True
    assert item.allergens == ["peanut"]
    assert item.unit_price_inr == 228
    assert item.quantity == 2
    assert item.line_total_inr == 456
    assert order.subtotal_inr == 456


async def test_cancel_while_preparing_succeeds(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
    frozen_clock: Any,
) -> None:
    user = context_for(await make_user({"diet": "veg"}))
    order = await place_d0001(db_session, user)
    frozen_clock.set(order.schedule.preparing_at)

    cancelled = await orders.cancel_order(db_session, user=user, order_id=order.order_id)
    assert cancelled.status == "CANCELLED"
    assert cancelled.cancelled_at is not None
    assert cancelled.cancellable is False
    assert cancelled.is_terminal is True


async def test_cancel_after_out_for_delivery_is_refused(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
    frozen_clock: Any,
) -> None:
    user = context_for(await make_user({"diet": "veg"}))
    order = await place_d0001(db_session, user)
    frozen_clock.set(order.schedule.out_for_delivery_at)

    with pytest.raises(AppError) as raised:
        await orders.cancel_order(db_session, user=user, order_id=order.order_id)
    assert raised.value.code == "order_not_cancellable"
    assert raised.value.http_status == 409
    tracked = await orders.track_order(db_session, user=user, order_id=order.order_id)
    assert tracked.status == "OUT_FOR_DELIVERY"


async def test_another_users_order_is_not_found(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    owner = context_for(await make_user({"diet": "veg"}))
    other = context_for(await make_user({"diet": "veg"}))
    order = await place_d0001(db_session, owner)

    with pytest.raises(AppError) as raised:
        await orders.track_order(db_session, user=other, order_id=order.order_id)
    assert raised.value.code == "order_not_found"
    assert raised.value.http_status == 404

    with pytest.raises(AppError) as cancel_error:
        await orders.cancel_order(db_session, user=other, order_id=order.order_id)
    assert cancel_error.value.code == "order_not_found"


async def test_unknown_order_id_is_not_found(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user({"diet": "veg"}))
    for bad_id in ("not-a-uuid", "00000000-0000-0000-0000-000000000000"):
        with pytest.raises(AppError) as raised:
            await orders.track_order(db_session, user=user, order_id=bad_id)
        assert raised.value.code == "order_not_found"


async def test_order_history_is_scoped_to_the_caller(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    owner = context_for(await make_user({"diet": "veg"}))
    other = context_for(await make_user({"diet": "veg"}))
    order = await place_d0001(db_session, owner)

    history = await orders.list_orders(db_session, user=owner)
    assert [item.order_id for item in history] == [order.order_id]
    assert await orders.list_orders(db_session, user=other) == []


async def test_placed_order_opens_a_fresh_empty_cart(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user({"diet": "veg"}))
    await place_d0001(db_session, user)
    fresh = await carts.get_cart(db_session, user=user)
    assert fresh.is_empty is True
    assert fresh.items == []


async def test_multi_dish_order_eta_uses_the_slowest_prep_time(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    """D0001 has prep 10 and D0008 prep 30, so the order promise is 60 minutes, not 40."""
    user = context_for(await make_user({"diet": "veg"}))
    await carts.add_item(db_session, user=user, dish_id="D0001")
    await carts.add_item(db_session, user=user, dish_id="D0008")
    confirmation = await confirmations.preview_order(db_session, user=user)
    order = await orders.place_order(
        db_session, user=user, confirmation_id=str(confirmation.confirmation_id)
    )

    slowest_prep = 30
    travel_minutes = haversine_km(13.04221, 77.61355, BENGALURU_LAT, BENGALURU_LNG) / 20.0 * 60.0
    expected = math.ceil(slowest_prep + travel_minutes + 5.0)
    assert expected == 60
    assert order.eta_minutes == expected
    assert order.eta_minutes != 40
    assert order.promised_by == order.schedule.placed_at + dt.timedelta(minutes=expected)
    assert minutes_between(order.schedule.placed_at, order.schedule.delivered_at) == pytest.approx(
        float(expected)
    )
    assert minutes_between(
        order.schedule.placed_at, order.schedule.out_for_delivery_at
    ) == pytest.approx(round(0.6 * expected))


async def test_second_cancel_of_the_same_order_is_refused(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user({"diet": "veg"}))
    order = await place_d0001(db_session, user)
    await orders.cancel_order(db_session, user=user, order_id=order.order_id)

    with pytest.raises(AppError) as raised:
        await orders.cancel_order(db_session, user=user, order_id=order.order_id)
    assert raised.value.code == "order_not_cancellable"
    assert raised.value.http_status == 409


@dataclass(frozen=True)
class StubOrder:
    """Minimal schedule carrier, proving resolve_status needs nothing else."""

    cancelled_at: dt.datetime | None
    scheduled_accept_at: dt.datetime
    scheduled_prepare_at: dt.datetime
    scheduled_out_for_delivery_at: dt.datetime
    scheduled_delivered_at: dt.datetime


def test_resolve_status_is_a_pure_function_of_the_schedule() -> None:
    placed_at = dt.datetime(2026, 1, 1, 9, 0, tzinfo=dt.timezone.utc)
    schedule = simulator.build_schedule(placed_at, 40)
    order = StubOrder(
        cancelled_at=None,
        scheduled_accept_at=schedule.accepted_at,
        scheduled_prepare_at=schedule.preparing_at,
        scheduled_out_for_delivery_at=schedule.out_for_delivery_at,
        scheduled_delivered_at=schedule.delivered_at,
    )
    assert simulator.resolve_status(order, placed_at) == "PLACED"
    assert simulator.resolve_status(order, schedule.accepted_at) == "ACCEPTED"
    assert simulator.resolve_status(order, schedule.preparing_at) == "PREPARING"
    assert simulator.resolve_status(order, schedule.out_for_delivery_at) == "OUT_FOR_DELIVERY"
    assert simulator.resolve_status(order, schedule.delivered_at) == "DELIVERED"
    cancelled = StubOrder(
        cancelled_at=placed_at,
        scheduled_accept_at=schedule.accepted_at,
        scheduled_prepare_at=schedule.preparing_at,
        scheduled_out_for_delivery_at=schedule.out_for_delivery_at,
        scheduled_delivered_at=schedule.delivered_at,
    )
    assert simulator.resolve_status(cancelled, schedule.delivered_at) == "CANCELLED"


def test_schedule_guards_keep_a_tiny_eta_monotonic() -> None:
    placed_at = dt.datetime(2026, 1, 1, 9, 0, tzinfo=dt.timezone.utc)
    schedule = simulator.build_schedule(placed_at, 4)
    assert schedule.accepted_at > placed_at
    assert schedule.preparing_at >= schedule.accepted_at
    assert schedule.out_for_delivery_at >= schedule.preparing_at + dt.timedelta(minutes=2)
    assert schedule.delivered_at >= schedule.out_for_delivery_at + dt.timedelta(minutes=3)


def test_schedule_uses_the_configured_ratios() -> None:
    placed_at = dt.datetime(2026, 1, 1, 9, 0, tzinfo=dt.timezone.utc)
    schedule = simulator.build_schedule(placed_at, 60)
    assert minutes_between(placed_at, schedule.out_for_delivery_at) == pytest.approx(36.0)
    assert minutes_between(placed_at, schedule.delivered_at) == pytest.approx(60.0)
