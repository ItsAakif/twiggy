"""Confirmation invariant tests: every refusal path plus the no double spend race.

Why: this is the security invariant the brief asks about in the walkthrough, so
each documented check is provoked on its own, and the race is exercised with two
real connections so the conditional UPDATE is what actually stops the second order.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.commerce import carts, confirmations, orders
from app.commerce.schemas import OrderView, UserContext
from app.core.config import Settings
from app.core.errors import AppError

BENGALURU = (12.9716, 77.5946)


def context_for(user_id: Any) -> UserContext:
    return UserContext(
        user_id=user_id, diet="veg", allergens=(), lat=BENGALURU[0], lng=BENGALURU[1]
    )


async def preview_with_item(session: AsyncSession, user: UserContext, quantity: int = 1):
    await carts.add_item(session, user=user, dish_id="D0001", quantity=quantity)
    return await confirmations.preview_order(session, user=user)


async def test_place_without_a_confirmation_id_is_refused(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user({"diet": "veg"}))
    await carts.add_item(db_session, user=user, dish_id="D0001")
    with pytest.raises(AppError) as raised:
        await orders.place_order(db_session, user=user, confirmation_id="")
    assert raised.value.code == "confirmation_required"
    assert raised.value.http_status == 422


async def test_place_with_an_unknown_confirmation_id_is_not_found(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user({"diet": "veg"}))
    await carts.add_item(db_session, user=user, dish_id="D0001")
    for token in (str(uuid.uuid4()), "not-a-uuid"):
        with pytest.raises(AppError) as raised:
            await orders.place_order(db_session, user=user, confirmation_id=token)
        assert raised.value.code == "confirmation_not_found"
        assert raised.value.http_status == 404


async def test_another_users_confirmation_is_not_found_and_stays_usable(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    owner = context_for(await make_user({"diet": "veg"}))
    other = context_for(await make_user({"diet": "veg"}))
    confirmation = await preview_with_item(db_session, owner)

    with pytest.raises(AppError) as raised:
        await orders.place_order(
            db_session, user=other, confirmation_id=str(confirmation.confirmation_id)
        )
    assert raised.value.code == "confirmation_not_found"

    placed = await orders.place_order(
        db_session, user=owner, confirmation_id=str(confirmation.confirmation_id)
    )
    assert placed.status == "PLACED"


async def test_expired_confirmation_is_reported_as_expired(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
    frozen_clock: Any,
) -> None:
    user = context_for(await make_user({"diet": "veg"}))
    confirmation = await preview_with_item(db_session, user)
    frozen_clock.set(confirmation.expires_at + dt.timedelta(seconds=1))

    with pytest.raises(AppError) as raised:
        await orders.place_order(
            db_session, user=user, confirmation_id=str(confirmation.confirmation_id)
        )
    assert raised.value.code == "confirmation_expired"
    assert raised.value.http_status == 410


async def test_a_consumed_confirmation_cannot_be_reused(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user({"diet": "veg"}))
    confirmation = await preview_with_item(db_session, user)
    first = await orders.place_order(
        db_session, user=user, confirmation_id=str(confirmation.confirmation_id)
    )
    assert first.status == "PLACED"

    with pytest.raises(AppError) as raised:
        await orders.place_order(
            db_session, user=user, confirmation_id=str(confirmation.confirmation_id)
        )
    assert raised.value.code == "confirmation_consumed"
    assert raised.value.http_status == 409

    order_count = (
        await db_session.execute(
            text("SELECT count(*) FROM orders WHERE user_id = :user_id"),
            {"user_id": user.user_id},
        )
    ).scalar_one()
    assert order_count == 1


async def test_cart_edit_after_preview_is_a_cart_mismatch(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user({"diet": "veg"}))
    confirmation = await preview_with_item(db_session, user)
    await carts.add_item(db_session, user=user, dish_id="D0001", quantity=1)

    with pytest.raises(AppError) as raised:
        await orders.place_order(
            db_session, user=user, confirmation_id=str(confirmation.confirmation_id)
        )
    assert raised.value.code == "confirmation_cart_mismatch"
    assert raised.value.http_status == 409


async def test_clearing_the_cart_after_preview_is_a_cart_mismatch(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user({"diet": "veg"}))
    confirmation = await preview_with_item(db_session, user)
    await carts.clear_cart(db_session, user=user)

    with pytest.raises(AppError) as raised:
        await orders.place_order(
            db_session, user=user, confirmation_id=str(confirmation.confirmation_id)
        )
    assert raised.value.code == "confirmation_cart_mismatch"


async def test_menu_price_edit_keeps_the_confirmed_cart_and_snapshot(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    """The hash binds the quoted unit price stored on the line, not the live menu price.

    Documented consequence: editing dishes.price_inr does not invalidate a minted
    confirmation, because the user was quoted the snapshot and the order keeps it.
    Any change to the cart itself does invalidate, which the tests above cover.
    """
    user = context_for(await make_user({"diet": "veg"}))
    confirmation = await preview_with_item(db_session, user)
    await db_session.execute(text("UPDATE dishes SET price_inr = 999 WHERE id = 'D0001'"))

    order = await orders.place_order(
        db_session, user=user, confirmation_id=str(confirmation.confirmation_id)
    )
    assert order.total_inr == confirmation.total_inr == 343
    assert order.items[0].unit_price_inr == 343


async def test_happy_path_consumes_once_and_reopens_an_empty_cart(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user({"diet": "veg"}))
    confirmation = await preview_with_item(db_session, user, quantity=2)
    order = await orders.place_order(
        db_session, user=user, confirmation_id=str(confirmation.confirmation_id)
    )

    record = (
        await db_session.execute(
            text("SELECT consumed, consumed_at, order_id FROM confirmations WHERE id = :id"),
            {"id": confirmation.confirmation_id},
        )
    ).one()
    assert record.consumed is True
    assert record.consumed_at is not None
    assert record.order_id == order.order_id

    statuses = (
        await db_session.execute(
            text("SELECT status FROM carts WHERE user_id = :user_id"),
            {"user_id": user.user_id},
        )
    ).scalars().all()
    assert sorted(statuses) == ["active", "converted"]

    fresh = await carts.get_cart(db_session, user=user)
    assert fresh.is_empty is True
    assert order.total_inr == 686


async def test_multiple_live_confirmations_are_allowed(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user({"diet": "veg"}))
    await carts.add_item(db_session, user=user, dish_id="D0001")
    first = await confirmations.preview_order(db_session, user=user)
    second = await confirmations.preview_order(db_session, user=user)
    assert first.confirmation_id != second.confirmation_id

    live = (
        await db_session.execute(
            text(
                "SELECT count(*) FROM confirmations WHERE user_id = :user_id AND consumed = false"
            ),
            {"user_id": user.user_id},
        )
    ).scalar_one()
    assert live == 2

    placed = await orders.place_order(
        db_session, user=user, confirmation_id=str(first.confirmation_id)
    )
    assert placed.status == "PLACED"

async def _seed_user_with_confirmation(
    maker: Any, *, confirmations_to_mint: int = 1
) -> tuple[UserContext, list[str]]:
    """Commit a user, a cart with D0001 and one or more confirmations for that cart."""
    async with maker() as setup:
        user_id = (
            await setup.execute(text("INSERT INTO users (source) VALUES ('eval') RETURNING id"))
        ).scalar_one()
        await setup.execute(
            text(
                "INSERT INTO user_profiles (user_id, diet, allergens, city, lat, lng) "
                "VALUES (:user_id, 'veg', CAST('{}' AS text[]), 'Bengaluru', 12.9716, 77.5946)"
            ),
            {"user_id": user_id},
        )
        user = context_for(user_id)
        await carts.add_item(setup, user=user, dish_id="D0001")
        tokens = []
        for _ in range(confirmations_to_mint):
            confirmation = await confirmations.preview_order(setup, user=user)
            tokens.append(str(confirmation.confirmation_id))
        await setup.commit()
    return user, tokens


async def _place_with_own_connection(maker: Any, user: UserContext, token: str) -> OrderView:
    """Attempt a placement on its own connection, committing only on success."""
    async with maker() as session:
        try:
            view = await orders.place_order(session, user=user, confirmation_id=token)
            await session.commit()
            return view
        except BaseException:
            await session.rollback()
            raise


async def _cleanup_user(maker: Any, user_id: Any) -> None:
    """Remove everything the concurrency tests committed, so the shared database stays clean."""
    async with maker() as cleanup:
        for statement in (
            "DELETE FROM order_items WHERE order_id IN "
            "(SELECT id FROM orders WHERE user_id = :user_id)",
            "DELETE FROM orders WHERE user_id = :user_id",
            "DELETE FROM confirmations WHERE user_id = :user_id",
            "DELETE FROM carts WHERE user_id = :user_id",
            "DELETE FROM user_profiles WHERE user_id = :user_id",
            "DELETE FROM users WHERE id = :user_id",
        ):
            await cleanup.execute(text(statement), {"user_id": user_id})
        await cleanup.commit()


async def _count_orders(maker: Any, user_id: Any) -> int:
    async with maker() as check:
        return (
            await check.execute(
                text("SELECT count(*) FROM orders WHERE user_id = :user_id"),
                {"user_id": user_id},
            )
        ).scalar_one()


async def test_sibling_confirmation_cannot_replay_a_rebuilt_cart(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    """Mint A and B, place A, rebuild the identical cart, then B must be dead.

    Why: the hash cannot tell a rebuilt identical cart from the original, so the
    only safe answer is that placing an order retires every sibling confirmation.
    """
    user = context_for(await make_user({"diet": "veg"}))
    await carts.add_item(db_session, user=user, dish_id="D0003")
    first = await confirmations.preview_order(db_session, user=user)
    second = await confirmations.preview_order(db_session, user=user)
    assert first.confirmation_id != second.confirmation_id

    placed = await orders.place_order(
        db_session, user=user, confirmation_id=str(first.confirmation_id)
    )
    assert placed.status == "PLACED"

    sibling = (
        await db_session.execute(
            text("SELECT consumed FROM confirmations WHERE id = :id"),
            {"id": second.confirmation_id},
        )
    ).scalar_one()
    assert sibling is True

    rebuilt = await carts.add_item(db_session, user=user, dish_id="D0003")
    rebuilt_lines = await carts.load_cart_lines(db_session, rebuilt.cart_id)
    assert carts.cart_hash(rebuilt.restaurant_id, rebuilt_lines) == second.cart_hash

    with pytest.raises(AppError) as raised:
        await orders.place_order(
            db_session, user=user, confirmation_id=str(second.confirmation_id)
        )
    assert raised.value.code == "confirmation_consumed"
    assert raised.value.http_status == 409

    order_count = (
        await db_session.execute(
            text("SELECT count(*) FROM orders WHERE user_id = :user_id"),
            {"user_id": user.user_id},
        )
    ).scalar_one()
    assert order_count == 1


async def test_two_concurrent_place_calls_create_exactly_one_order(
    settings: Settings, seeded_db: None, frozen_clock: Any
) -> None:
    """Two real connections, one confirmation: the conditional UPDATE decides."""
    engine = create_async_engine(settings.test_database_url, poolclass=NullPool)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    user_id: Any = None
    try:
        user, tokens = await _seed_user_with_confirmation(maker, confirmations_to_mint=1)
        user_id = user.user_id
        results = await asyncio.gather(
            _place_with_own_connection(maker, user, tokens[0]),
            _place_with_own_connection(maker, user, tokens[0]),
            return_exceptions=True,
        )
        successes = [result for result in results if isinstance(result, OrderView)]
        failures = [result for result in results if isinstance(result, BaseException)]

        assert len(successes) == 1
        assert len(failures) == 1
        assert isinstance(failures[0], AppError)
        assert failures[0].code == "confirmation_consumed"
        assert await _count_orders(maker, user_id) == 1
    finally:
        await _cleanup_user(maker, user_id)
        await engine.dispose()


async def test_placing_two_live_confirmations_for_one_cart_creates_one_order(
    settings: Settings, seeded_db: None, frozen_clock: Any
) -> None:
    """The cart row lock is what stops a second order from the same cart."""
    engine = create_async_engine(settings.test_database_url, poolclass=NullPool)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    user_id: Any = None
    try:
        user, tokens = await _seed_user_with_confirmation(maker, confirmations_to_mint=2)
        user_id = user.user_id
        results = await asyncio.gather(
            _place_with_own_connection(maker, user, tokens[0]),
            _place_with_own_connection(maker, user, tokens[1]),
            return_exceptions=True,
        )
        successes = [result for result in results if isinstance(result, OrderView)]
        failures = [result for result in results if isinstance(result, BaseException)]

        assert len(successes) == 1
        assert len(failures) == 1
        assert isinstance(failures[0], AppError)
        assert failures[0].code in {
            "confirmation_consumed",
            "confirmation_cart_mismatch",
            "cart_empty",
        }
        assert await _count_orders(maker, user_id) == 1
    finally:
        await _cleanup_user(maker, user_id)
        await engine.dispose()
