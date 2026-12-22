"""Order placement, tracking and cancellation on top of a consumed confirmation.

Why the status is never read from the column: the simulator derives it from the
stored schedule and the injectable clock, so tracking is deterministic and a test
can time travel. The status column only records PLACED at insert and CANCELLED
when a customer cancels, which the database CHECK ties to cancelled_at.

Services never commit; the caller owns the transaction.
"""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce import carts, confirmations
from app.commerce.eta import dish_eta_minutes, haversine_km
from app.commerce.schemas import (
    OrderItemView,
    OrderScheduleView,
    OrderView,
    UserContext,
)
from app.commerce.simulator import (
    build_schedule,
    is_cancellable,
    is_terminal,
    minutes_remaining,
    resolve_status,
)
from app.core import clock
from app.core.errors import AppError

ORDER_SELECT = """
SELECT o.id, o.user_id, o.restaurant_id, o.confirmation_id, o.status, o.placed_at,
       o.scheduled_accept_at, o.scheduled_prepare_at, o.scheduled_out_for_delivery_at,
       o.scheduled_delivered_at, o.cancelled_at, o.cancellation_reason,
       o.subtotal_inr, o.delivery_fee_inr, o.total_inr, o.eta_minutes, o.promised_by,
       o.travel_km, o.delivery_lat, o.delivery_lng, o.delivery_address, o.created_at,
       r.name AS restaurant_name
FROM orders o
JOIN restaurants r ON r.id = o.restaurant_id
"""

ORDER_ITEMS_SELECT = """
SELECT dish_id, name_snapshot, veg_type_snapshot, jain_friendly_snapshot,
       allergens_snapshot, quantity, unit_price_inr, line_total_inr
FROM order_items
WHERE order_id = :order_id
ORDER BY dish_id
"""

DEFAULT_ORDER_LIMIT = 20

INSERT_ORDER_SQL = """
INSERT INTO orders (
    user_id, restaurant_id, confirmation_id, status, placed_at, scheduled_accept_at,
    scheduled_prepare_at, scheduled_out_for_delivery_at, scheduled_delivered_at,
    subtotal_inr, delivery_fee_inr, total_inr, eta_minutes, promised_by, travel_km,
    delivery_lat, delivery_lng, delivery_address, created_at, updated_at
) VALUES (
    :user_id, :restaurant_id, :confirmation_id, 'PLACED', :placed_at, :scheduled_accept_at,
    :scheduled_prepare_at, :scheduled_out_for_delivery_at, :scheduled_delivered_at,
    :subtotal_inr, :delivery_fee_inr, :total_inr, :eta_minutes, :promised_by, :travel_km,
    :delivery_lat, :delivery_lng, :delivery_address, :now, :now
) RETURNING id
"""

INSERT_ORDER_ITEM_SQL = """
INSERT INTO order_items (
    order_id, dish_id, name_snapshot, veg_type_snapshot, jain_friendly_snapshot,
    allergens_snapshot, quantity, unit_price_inr, line_total_inr
) VALUES (
    :order_id, :dish_id, :name_snapshot, :veg_type_snapshot, :jain_friendly_snapshot,
    CAST(:allergens_snapshot AS text[]), :quantity, :unit_price_inr, :line_total_inr
)
"""


def _delivery_address(user: UserContext) -> str:
    """Address snapshot: the profile line when present, else the city centre label."""
    if user.address_line:
        return user.address_line
    return f"{user.city} city centre"


async def _fetch_order_row(
    session: AsyncSession, *, order_id: uuid.UUID, user_id: uuid.UUID
) -> Any:
    row = (
        await session.execute(
            text(ORDER_SELECT + " WHERE o.id = :order_id AND o.user_id = :user_id"),
            {"order_id": order_id, "user_id": user_id},
        )
    ).first()
    if row is None:
        raise AppError(
            "order_not_found",
            "no order matches that id",
            details={"order_id": str(order_id)},
        )
    return row


async def _order_items(session: AsyncSession, order_id: uuid.UUID) -> list[OrderItemView]:
    rows = (
        await session.execute(text(ORDER_ITEMS_SELECT), {"order_id": order_id})
    ).all()
    return [
        OrderItemView(
            dish_id=row.dish_id,
            name=row.name_snapshot,
            veg_type=row.veg_type_snapshot,
            jain_friendly=row.jain_friendly_snapshot,
            allergens=list(row.allergens_snapshot),
            quantity=row.quantity,
            unit_price_inr=row.unit_price_inr,
            line_total_inr=row.line_total_inr,
        )
        for row in rows
    ]


async def _order_view(session: AsyncSession, row: Any, now: dt.datetime) -> OrderView:
    items = await _order_items(session, row.id)
    status = resolve_status(row, now)
    return OrderView(
        order_id=row.id,
        confirmation_id=row.confirmation_id,
        restaurant_id=row.restaurant_id,
        restaurant_name=row.restaurant_name,
        status=status,
        items=items,
        item_count=sum(item.quantity for item in items),
        subtotal_inr=row.subtotal_inr,
        delivery_fee_inr=row.delivery_fee_inr,
        total_inr=row.total_inr,
        eta_minutes=row.eta_minutes,
        eta_minutes_remaining=minutes_remaining(row, now),
        promised_by=row.promised_by,
        travel_km=float(row.travel_km),
        delivery_address=row.delivery_address,
        delivery_lat=float(row.delivery_lat),
        delivery_lng=float(row.delivery_lng),
        schedule=OrderScheduleView(
            placed_at=row.placed_at,
            accepted_at=row.scheduled_accept_at,
            preparing_at=row.scheduled_prepare_at,
            out_for_delivery_at=row.scheduled_out_for_delivery_at,
            delivered_at=row.scheduled_delivered_at,
        ),
        placed_at=row.placed_at,
        cancelled_at=row.cancelled_at,
        cancellable=is_cancellable(status),
        is_terminal=is_terminal(status),
        warnings=[],
    )


def _parse_order_id(order_id: str | uuid.UUID) -> uuid.UUID:
    try:
        return order_id if isinstance(order_id, uuid.UUID) else uuid.UUID(str(order_id))
    except (ValueError, AttributeError, TypeError) as exc:
        raise AppError(
            "order_not_found",
            "no order matches that id",
            details={"order_id": str(order_id)},
        ) from exc


async def place_order(
    session: AsyncSession, *, user: UserContext, confirmation_id: str
) -> OrderView:
    """Consume the confirmation, then write the order, its snapshots and its schedule."""
    consumption = await confirmations.validate_and_consume(
        session, user=user, confirmation_id=confirmation_id
    )
    user_id = user.require_user_id()
    now = clock.now()
    restaurant = consumption.restaurant
    lines = consumption.lines
    totals = consumption.totals

    # Why the maximum: the kitchen finishes when the slowest dish does, so an order
    # ETA uses MAX prep plus one travel leg. MIN stays the search listing semantics.
    max_prep = max((line.prep_minutes for line in lines), default=0)
    eta = dish_eta_minutes(
        max_prep, restaurant.lat, restaurant.lng, user.lat, user.lng
    )
    schedule = build_schedule(now, eta)
    travel_km = haversine_km(restaurant.lat, restaurant.lng, user.lat, user.lng)

    order_id = (
        await session.execute(
            text(INSERT_ORDER_SQL),
            {
                "user_id": user_id,
                "restaurant_id": restaurant.restaurant_id,
                "confirmation_id": consumption.confirmation.confirmation_id,
                "placed_at": schedule.placed_at,
                "scheduled_accept_at": schedule.accepted_at,
                "scheduled_prepare_at": schedule.preparing_at,
                "scheduled_out_for_delivery_at": schedule.out_for_delivery_at,
                "scheduled_delivered_at": schedule.delivered_at,
                "subtotal_inr": totals.subtotal_inr,
                "delivery_fee_inr": totals.delivery_fee_inr,
                "total_inr": totals.total_inr,
                "eta_minutes": eta,
                "promised_by": schedule.delivered_at,
                "travel_km": travel_km,
                "delivery_lat": user.lat,
                "delivery_lng": user.lng,
                "delivery_address": _delivery_address(user),
                "now": now,
            },
        )
    ).scalar_one()

    for line in lines:
        await session.execute(
            text(INSERT_ORDER_ITEM_SQL),
            {
                "order_id": order_id,
                "dish_id": line.dish_id,
                "name_snapshot": line.name,
                "veg_type_snapshot": line.veg_type,
                "jain_friendly_snapshot": line.jain_friendly,
                "allergens_snapshot": list(line.allergens),
                "quantity": line.quantity,
                "unit_price_inr": line.unit_price_inr,
                "line_total_inr": line.line_total_inr,
            },
        )

    await confirmations.link_order(
        session,
        confirmation_id=consumption.confirmation.confirmation_id,
        order_id=order_id,
    )
    await carts.mark_cart_converted(session, consumption.cart.cart_id)

    row = await _fetch_order_row(session, order_id=order_id, user_id=user_id)
    return await _order_view(session, row, now)


async def track_order(
    session: AsyncSession, *, user: UserContext, order_id: str | uuid.UUID
) -> OrderView:
    """Computed status plus the full schedule; the order must belong to the caller."""
    user_id = user.require_user_id()
    row = await _fetch_order_row(session, order_id=_parse_order_id(order_id), user_id=user_id)
    return await _order_view(session, row, clock.now())


async def cancel_order(
    session: AsyncSession,
    *,
    user: UserContext,
    order_id: str | uuid.UUID,
    reason: str | None = None,
) -> OrderView:
    """Cancel while the computed status is still PLACED, ACCEPTED or PREPARING."""
    user_id = user.require_user_id()
    parsed = _parse_order_id(order_id)
    row = await _fetch_order_row(session, order_id=parsed, user_id=user_id)
    now = clock.now()
    status = resolve_status(row, now)
    if not is_cancellable(status):
        raise AppError(
            "order_not_cancellable",
            f"the order is already {status}, so it can no longer be cancelled",
            details={"order_id": str(parsed), "status": status},
        )
    result = await session.execute(
        text(
            "UPDATE orders SET cancelled_at = :now, cancellation_reason = :reason, "
            "status = 'CANCELLED', updated_at = :now "
            "WHERE id = :order_id AND user_id = :user_id AND cancelled_at IS NULL"
        ),
        {
            "order_id": parsed,
            "user_id": user_id,
            "now": now,
            "reason": reason or "cancelled by the customer",
        },
    )
    if not result.rowcount:
        # Why: two cancel calls (or a concurrent pair) must not both report success.
        raise AppError(
            "order_not_cancellable",
            "this order is already cancelled",
            details={"order_id": str(parsed), "status": "CANCELLED"},
        )
    refreshed = await _fetch_order_row(session, order_id=parsed, user_id=user_id)
    return await _order_view(session, refreshed, now)


async def list_orders(
    session: AsyncSession, *, user: UserContext, limit: int = DEFAULT_ORDER_LIMIT
) -> list[OrderView]:
    """Recent orders for the caller, newest first, for history and preference memory."""
    user_id = user.require_user_id()
    now = clock.now()
    rows = (
        await session.execute(
            text(
                ORDER_SELECT + " WHERE o.user_id = :user_id ORDER BY o.placed_at DESC, "
                "o.id DESC LIMIT :limit"
            ),
            {"user_id": user_id, "limit": limit},
        )
    ).all()
    return [await _order_view(session, row, now) for row in rows]
