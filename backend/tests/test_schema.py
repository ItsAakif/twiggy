"""Schema level tests: the database itself must reject invalid rows.

Why: cart, order and guardrail rules are enforced in SQL, so a passing service
test is not enough evidence that a bypass is impossible.
"""

from __future__ import annotations

import datetime as dt
import math
import uuid
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

UTC = dt.timezone.utc
BASE_TIME = dt.datetime(2026, 1, 1, 9, 0, tzinfo=UTC)
EARTH_RADIUS_KM = 6371.0088


async def _expect_integrity_error(
    session: AsyncSession, statement: str, params: dict[str, object]
) -> None:
    """Run a statement inside a savepoint and require the database to reject it."""
    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await session.execute(text(statement), params)


async def _insert_cart(session: AsyncSession, user_id: uuid.UUID, status: str = "active") -> uuid.UUID:
    return (
        await session.execute(
            text(
                "INSERT INTO carts (user_id, status, restaurant_id) "
                "VALUES (:user_id, :status, 'R001') RETURNING id"
            ),
            {"user_id": user_id, "status": status},
        )
    ).scalar_one()


async def _insert_confirmation(session: AsyncSession, user_id: uuid.UUID) -> uuid.UUID:
    return (
        await session.execute(
            text(
                """
                INSERT INTO confirmations (
                    user_id, cart_hash, subtotal_inr, total_inr, items_snapshot, expires_at
                ) VALUES (
                    :user_id, 'hash-1', 100, 100, CAST('[]' AS jsonb), :expires_at
                ) RETURNING id
                """
            ),
            {"user_id": user_id, "expires_at": BASE_TIME + dt.timedelta(minutes=5)},
        )
    ).scalar_one()


async def _insert_order(
    session: AsyncSession,
    user_id: uuid.UUID,
    confirmation_id: uuid.UUID,
    placed_at: dt.datetime,
    accept_at: dt.datetime,
    status: str = "PLACED",
    cancelled_at: dt.datetime | None = None,
) -> uuid.UUID:
    return (
        await session.execute(
            text(
                """
                INSERT INTO orders (
                    user_id, restaurant_id, confirmation_id, status, placed_at,
                    scheduled_accept_at, scheduled_prepare_at,
                    scheduled_out_for_delivery_at, scheduled_delivered_at,
                    cancelled_at, subtotal_inr, total_inr, eta_minutes, promised_by,
                    travel_km, delivery_lat, delivery_lng, delivery_address
                ) VALUES (
                    :user_id, 'R001', :confirmation_id, :status, :placed_at,
                    :accept_at, :prepare_at, :out_at, :delivered_at,
                    :cancelled_at, 100, 100, 30, :promised_by,
                    2.5, 12.9716, 77.5946, '1 Test Road, Bengaluru'
                ) RETURNING id
                """
            ),
            {
                "user_id": user_id,
                "confirmation_id": confirmation_id,
                "status": status,
                "placed_at": placed_at,
                "accept_at": accept_at,
                "prepare_at": accept_at + dt.timedelta(minutes=3),
                "out_at": accept_at + dt.timedelta(minutes=10),
                "delivered_at": accept_at + dt.timedelta(minutes=25),
                "cancelled_at": cancelled_at,
                "promised_by": placed_at + dt.timedelta(minutes=30),
            },
        )
    ).scalar_one()


@pytest.mark.usefixtures("seeded_db")
async def test_orphan_cart_item_is_rejected(
    db_session: AsyncSession, make_user: Any
) -> None:
    user_id = await make_user()
    cart_id = await _insert_cart(db_session, user_id)
    await _expect_integrity_error(
        db_session,
        "INSERT INTO cart_items (cart_id, dish_id, quantity, unit_price_inr) "
        "VALUES (:cart_id, 'D9999', 1, 100)",
        {"cart_id": cart_id},
    )


@pytest.mark.usefixtures("seeded_db")
async def test_orphan_dish_is_rejected(db_session: AsyncSession) -> None:
    await _expect_integrity_error(
        db_session,
        "INSERT INTO dishes (id, restaurant_id, name, veg_type, jain_friendly, "
        "spice_level, price_inr, prep_minutes, rating) "
        "VALUES ('D9001', 'R999', 'Ghost Dish', 'veg', true, 1, 100, 10, 4.0)",
        {},
    )


async def test_bad_diet_value_is_rejected(db_session: AsyncSession) -> None:
    user_id = (
        await db_session.execute(
            text("INSERT INTO users (source) VALUES ('eval') RETURNING id")
        )
    ).scalar_one()
    await _expect_integrity_error(
        db_session,
        "INSERT INTO user_profiles (user_id, diet, city, lat, lng) "
        "VALUES (:user_id, 'keto', 'Bengaluru', 12.9716, 77.5946)",
        {"user_id": user_id},
    )


async def test_eval_user_cannot_carry_credentials(db_session: AsyncSession) -> None:
    await _expect_integrity_error(
        db_session,
        "INSERT INTO users (source, email, password_hash) "
        "VALUES ('eval', 'someone@example.com', 'hash')",
        {},
    )


@pytest.mark.usefixtures("seeded_db")
@pytest.mark.parametrize("veg_type", ["fish", "VEG", ""])
async def test_bad_veg_type_is_rejected(db_session: AsyncSession, veg_type: str) -> None:
    await _expect_integrity_error(
        db_session,
        "INSERT INTO dishes (id, restaurant_id, name, veg_type, jain_friendly, "
        "spice_level, price_inr, prep_minutes, rating) "
        "VALUES ('D9002', 'R001', 'Bad Dish', :veg_type, true, 1, 100, 10, 4.0)",
        {"veg_type": veg_type},
    )


@pytest.mark.usefixtures("seeded_db")
@pytest.mark.parametrize("quantity", [0, 21, -1])
async def test_cart_quantity_bounds_are_rejected(
    db_session: AsyncSession, make_user: Any, quantity: int
) -> None:
    user_id = await make_user()
    cart_id = await _insert_cart(db_session, user_id)
    await _expect_integrity_error(
        db_session,
        "INSERT INTO cart_items (cart_id, dish_id, quantity, unit_price_inr) "
        "VALUES (:cart_id, 'D0001', :quantity, 343)",
        {"cart_id": cart_id, "quantity": quantity},
    )


@pytest.mark.usefixtures("seeded_db")
async def test_spice_level_above_five_is_rejected(db_session: AsyncSession) -> None:
    await _expect_integrity_error(
        db_session,
        "INSERT INTO dishes (id, restaurant_id, name, veg_type, jain_friendly, "
        "spice_level, price_inr, prep_minutes, rating) "
        "VALUES ('D9003', 'R001', 'Too Spicy', 'veg', true, 6, 100, 10, 4.0)",
        {},
    )


@pytest.mark.usefixtures("seeded_db")
async def test_non_monotonic_order_schedule_is_rejected(
    db_session: AsyncSession, make_user: Any
) -> None:
    user_id = await make_user()
    confirmation_id = await _insert_confirmation(db_session, user_id)
    await _expect_integrity_error(
        db_session,
        """
        INSERT INTO orders (
            user_id, restaurant_id, confirmation_id, placed_at, scheduled_accept_at,
            scheduled_prepare_at, scheduled_out_for_delivery_at, scheduled_delivered_at,
            subtotal_inr, total_inr, eta_minutes, promised_by, travel_km,
            delivery_lat, delivery_lng, delivery_address
        ) VALUES (
            :user_id, 'R001', :confirmation_id, :placed_at, :accept_at,
            :prepare_at, :out_at, :delivered_at, 100, 100, 30, :promised_by, 2.5,
            12.9716, 77.5946, '1 Test Road, Bengaluru'
        )
        """,
        {
            "user_id": user_id,
            "confirmation_id": confirmation_id,
            "placed_at": BASE_TIME,
            # Accepting before the order was placed breaks the stored schedule.
            "accept_at": BASE_TIME - dt.timedelta(minutes=1),
            "prepare_at": BASE_TIME + dt.timedelta(minutes=5),
            "out_at": BASE_TIME + dt.timedelta(minutes=12),
            "delivered_at": BASE_TIME + dt.timedelta(minutes=25),
            "promised_by": BASE_TIME + dt.timedelta(minutes=30),
        },
    )


@pytest.mark.usefixtures("seeded_db")
async def test_cancelled_status_requires_cancelled_at(
    db_session: AsyncSession, make_user: Any
) -> None:
    user_id = await make_user()
    confirmation_id = await _insert_confirmation(db_session, user_id)
    await _expect_integrity_error(
        db_session,
        """
        INSERT INTO orders (
            user_id, restaurant_id, confirmation_id, status, placed_at,
            scheduled_accept_at, scheduled_prepare_at, scheduled_out_for_delivery_at,
            scheduled_delivered_at, cancelled_at, subtotal_inr, total_inr, eta_minutes,
            promised_by, travel_km, delivery_lat, delivery_lng, delivery_address
        ) VALUES (
            :user_id, 'R001', :confirmation_id, 'CANCELLED', :placed_at,
            :accept_at, :prepare_at, :out_at, :delivered_at, NULL, 100, 100, 30,
            :promised_by, 2.5, 12.9716, 77.5946, '1 Test Road, Bengaluru'
        )
        """,
        {
            "user_id": user_id,
            "confirmation_id": confirmation_id,
            "placed_at": BASE_TIME,
            "accept_at": BASE_TIME + dt.timedelta(minutes=2),
            "prepare_at": BASE_TIME + dt.timedelta(minutes=5),
            "out_at": BASE_TIME + dt.timedelta(minutes=12),
            "delivered_at": BASE_TIME + dt.timedelta(minutes=25),
            "promised_by": BASE_TIME + dt.timedelta(minutes=30),
        },
    )


@pytest.mark.usefixtures("seeded_db")
async def test_non_cancelled_status_rejects_cancelled_at(
    db_session: AsyncSession, make_user: Any
) -> None:
    user_id = await make_user()
    confirmation_id = await _insert_confirmation(db_session, user_id)
    await _expect_integrity_error(
        db_session,
        """
        INSERT INTO orders (
            user_id, restaurant_id, confirmation_id, status, placed_at,
            scheduled_accept_at, scheduled_prepare_at, scheduled_out_for_delivery_at,
            scheduled_delivered_at, cancelled_at, subtotal_inr, total_inr, eta_minutes,
            promised_by, travel_km, delivery_lat, delivery_lng, delivery_address
        ) VALUES (
            :user_id, 'R001', :confirmation_id, 'PLACED', :placed_at,
            :accept_at, :prepare_at, :out_at, :delivered_at, :cancelled_at, 100, 100, 30,
            :promised_by, 2.5, 12.9716, 77.5946, '1 Test Road, Bengaluru'
        )
        """,
        {
            "user_id": user_id,
            "confirmation_id": confirmation_id,
            "placed_at": BASE_TIME,
            "accept_at": BASE_TIME + dt.timedelta(minutes=2),
            "prepare_at": BASE_TIME + dt.timedelta(minutes=5),
            "out_at": BASE_TIME + dt.timedelta(minutes=12),
            "delivered_at": BASE_TIME + dt.timedelta(minutes=25),
            "cancelled_at": BASE_TIME + dt.timedelta(minutes=3),
            "promised_by": BASE_TIME + dt.timedelta(minutes=30),
        },
    )


@pytest.mark.usefixtures("seeded_db")
async def test_second_active_cart_is_rejected(
    db_session: AsyncSession, make_user: Any
) -> None:
    user_id = await make_user()
    await _insert_cart(db_session, user_id)
    await _expect_integrity_error(
        db_session,
        "INSERT INTO carts (user_id, status, restaurant_id) VALUES (:user_id, 'active', 'R002')",
        {"user_id": user_id},
    )


@pytest.mark.usefixtures("seeded_db")
async def test_converted_cart_allows_a_new_active_cart(
    db_session: AsyncSession, make_user: Any
) -> None:
    user_id = await make_user()
    first_cart = await _insert_cart(db_session, user_id)
    await db_session.execute(
        text("UPDATE carts SET status = 'converted' WHERE id = :cart_id"),
        {"cart_id": first_cart},
    )
    second_cart = await _insert_cart(db_session, user_id)
    assert second_cart != first_cart
    active = (
        await db_session.execute(
            text("SELECT count(*) FROM carts WHERE user_id = :user_id AND status = 'active'"),
            {"user_id": user_id},
        )
    ).scalar_one()
    assert active == 1


@pytest.mark.usefixtures("seeded_db")
async def test_deleting_a_cart_cascades_to_its_items(
    db_session: AsyncSession, make_user: Any
) -> None:
    user_id = await make_user()
    cart_id = await _insert_cart(db_session, user_id)
    await db_session.execute(
        text(
            "INSERT INTO cart_items (cart_id, dish_id, quantity, unit_price_inr) "
            "VALUES (:cart_id, 'D0001', 2, 343)"
        ),
        {"cart_id": cart_id},
    )
    await db_session.execute(text("DELETE FROM carts WHERE id = :cart_id"), {"cart_id": cart_id})
    remaining = (
        await db_session.execute(
            text("SELECT count(*) FROM cart_items WHERE cart_id = :cart_id"), {"cart_id": cart_id}
        )
    ).scalar_one()
    assert remaining == 0


@pytest.mark.usefixtures("seeded_db")
async def test_deleting_an_order_nulls_the_confirmation_link(
    db_session: AsyncSession, make_user: Any
) -> None:
    user_id = await make_user()
    confirmation_id = await _insert_confirmation(db_session, user_id)
    order_id = await _insert_order(
        db_session, user_id, confirmation_id, BASE_TIME, BASE_TIME + dt.timedelta(minutes=2)
    )
    await db_session.execute(
        text("UPDATE confirmations SET order_id = :order_id WHERE id = :confirmation_id"),
        {"order_id": order_id, "confirmation_id": confirmation_id},
    )
    linked = (
        await db_session.execute(
            text("SELECT order_id FROM confirmations WHERE id = :confirmation_id"),
            {"confirmation_id": confirmation_id},
        )
    ).scalar_one()
    assert linked == order_id

    await db_session.execute(text("DELETE FROM orders WHERE id = :order_id"), {"order_id": order_id})
    cleared = (
        await db_session.execute(
            text("SELECT order_id FROM confirmations WHERE id = :confirmation_id"),
            {"confirmation_id": confirmation_id},
        )
    ).scalar_one()
    assert cleared is None


def _python_eta(
    prep: int, r_lat: float, r_lng: float, u_lat: float, u_lng: float, speed: float, buffer: float
) -> int:
    haversine = 2 * EARTH_RADIUS_KM * math.asin(
        math.sqrt(
            math.sin(math.radians(r_lat - u_lat) / 2) ** 2
            + math.cos(math.radians(u_lat))
            * math.cos(math.radians(r_lat))
            * math.sin(math.radians(r_lng - u_lng) / 2) ** 2
        )
    )
    return math.ceil(prep + haversine / speed * 60.0 + buffer)


async def test_eta_function_matches_the_python_formula(db_session: AsyncSession) -> None:
    cases = [
        (10, 13.04221, 77.61355, 12.9716, 77.5946),
        (30, 19.0760, 72.8777, 19.0178, 72.8478),
        (20, 28.6139, 77.2090, 28.5355, 77.3910),
    ]
    for prep, r_lat, r_lng, u_lat, u_lng in cases:
        sql_eta = (
            await db_session.execute(
                text(
                    "SELECT twiggy_eta_minutes(:prep, :r_lat, :r_lng, :u_lat, :u_lng, "
                    "20.0, 5.0)"
                ),
                {
                    "prep": prep,
                    "r_lat": r_lat,
                    "r_lng": r_lng,
                    "u_lat": u_lat,
                    "u_lng": u_lng,
                },
            )
        ).scalar_one()
        assert sql_eta == _python_eta(prep, r_lat, r_lng, u_lat, u_lng, 20.0, 5.0)
