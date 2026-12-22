"""Order schedule builder and the pure status resolver.

Why: the lifecycle is deterministic and lazy, so the status is a function of the
stored schedule and the injected clock. Nothing writes status transitions and a
test can time travel by moving the clock.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Protocol

from app.core.config import get_settings
from app.core.enums import ORDER_STATUSES, OrderStatus

# Statuses after which a customer cancel is refused (Q9: allowed until PREPARING ends).
CANCELLABLE_STATUSES: frozenset[str] = frozenset({"PLACED", "ACCEPTED", "PREPARING"})
TERMINAL_STATUSES: frozenset[str] = frozenset({"DELIVERED", "CANCELLED"})

OUT_FOR_DELIVERY_MIN_AFTER_PREPARE_MINUTES = 2
DELIVERED_MIN_AFTER_OUT_FOR_DELIVERY_MINUTES = 3


@dataclass(frozen=True, slots=True)
class OrderSchedule:
    """The five instants stored on an order; the DB CHECK keeps them monotonic."""

    placed_at: dt.datetime
    accepted_at: dt.datetime
    preparing_at: dt.datetime
    out_for_delivery_at: dt.datetime
    delivered_at: dt.datetime


class ScheduledOrder(Protocol):
    """Anything carrying a schedule and a cancellation stamp can be resolved."""

    cancelled_at: dt.datetime | None
    scheduled_accept_at: dt.datetime
    scheduled_prepare_at: dt.datetime
    scheduled_out_for_delivery_at: dt.datetime
    scheduled_delivered_at: dt.datetime


def build_schedule(
    placed_at: dt.datetime,
    eta_minutes: int,
    *,
    accept_delay_minutes: float | None = None,
    prepare_delay_minutes: float | None = None,
    out_for_delivery_ratio: float | None = None,
) -> OrderSchedule:
    """Derive the four future instants from placed_at and the promised ETA.

    Why the guards: a very small ETA would otherwise schedule delivery before
    preparation, which the monotonic CHECK rejects, so the minimum gaps win.
    """
    settings = get_settings()
    accept_delay = (
        accept_delay_minutes if accept_delay_minutes is not None else settings.accept_delay_minutes
    )
    prepare_delay = (
        prepare_delay_minutes
        if prepare_delay_minutes is not None
        else settings.prepare_delay_minutes
    )
    ratio = (
        out_for_delivery_ratio
        if out_for_delivery_ratio is not None
        else settings.out_for_delivery_ratio
    )

    accepted_at = placed_at + dt.timedelta(minutes=accept_delay)
    preparing_at = placed_at + dt.timedelta(minutes=prepare_delay)
    if preparing_at < accepted_at:
        preparing_at = accepted_at

    out_for_delivery_at = placed_at + dt.timedelta(minutes=round(ratio * eta_minutes))
    earliest_out_for_delivery = preparing_at + dt.timedelta(
        minutes=OUT_FOR_DELIVERY_MIN_AFTER_PREPARE_MINUTES
    )
    if out_for_delivery_at < earliest_out_for_delivery:
        out_for_delivery_at = earliest_out_for_delivery

    delivered_at = placed_at + dt.timedelta(minutes=eta_minutes)
    earliest_delivered = out_for_delivery_at + dt.timedelta(
        minutes=DELIVERED_MIN_AFTER_OUT_FOR_DELIVERY_MINUTES
    )
    if delivered_at < earliest_delivered:
        delivered_at = earliest_delivered

    return OrderSchedule(
        placed_at=placed_at,
        accepted_at=accepted_at,
        preparing_at=preparing_at,
        out_for_delivery_at=out_for_delivery_at,
        delivered_at=delivered_at,
    )


def resolve_status(order: ScheduledOrder, now: dt.datetime) -> OrderStatus:
    """Computed status for one order at one instant; pure, no IO, no clock read."""
    if order.cancelled_at is not None:
        return "CANCELLED"
    if now >= order.scheduled_delivered_at:
        return "DELIVERED"
    if now >= order.scheduled_out_for_delivery_at:
        return "OUT_FOR_DELIVERY"
    if now >= order.scheduled_prepare_at:
        return "PREPARING"
    if now >= order.scheduled_accept_at:
        return "ACCEPTED"
    return "PLACED"


def status_index(status: str) -> int:
    """Position in the lifecycle, used by tests and by push notifications later."""
    normalized = status.upper()
    if normalized == "CANCELLED":
        return len(ORDER_STATUSES) - 1
    return ORDER_STATUSES.index(normalized)  # type: ignore[arg-type]


def is_cancellable(status: str) -> bool:
    """Cancel window ends once the order left the kitchen."""
    return status in CANCELLABLE_STATUSES


def is_terminal(status: str) -> bool:
    """Delivered and cancelled are final; nothing moves after them."""
    return status in TERMINAL_STATUSES


def minutes_remaining(order: ScheduledOrder, now: dt.datetime) -> int:
    """Whole minutes left until the scheduled delivery, never negative."""
    delta = (order.scheduled_delivered_at - now).total_seconds()
    return max(0, int(-(-delta // 60)))
