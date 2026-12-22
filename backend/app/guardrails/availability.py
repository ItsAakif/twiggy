"""Restaurant availability rules: is_open gates orders, open_hours are display only.

Why: the write path must re-read is_open inside the placing transaction, while a
closed restaurant still has to be browsable (add to cart warns, menu stays
readable). open_hours are stored and parsed but not enforced by default, because
the dataset hides the gate in is_open.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from app.core.errors import GuardrailViolation

CLOSED_WARNING_CODE = "restaurant_closed"
CLOSED_WARNING_MESSAGE = "This restaurant is closed and cannot take an order right now."


def closure_warning(
    *, restaurant_id: str | None = None, restaurant_name: str | None = None
) -> dict[str, Any]:
    """Warning payload attached to cart and menu responses for a closed restaurant."""
    return {
        "code": CLOSED_WARNING_CODE,
        "message": CLOSED_WARNING_MESSAGE,
        "restaurant_id": restaurant_id,
        "restaurant_name": restaurant_name,
    }


def restaurant_warnings(
    is_open: bool,
    *,
    restaurant_id: str | None = None,
    restaurant_name: str | None = None,
) -> list[dict[str, Any]]:
    """Warnings for a cart or menu, empty when the restaurant accepts orders."""
    if is_open:
        return []
    return [closure_warning(restaurant_id=restaurant_id, restaurant_name=restaurant_name)]


def ensure_restaurant_open(
    *,
    is_open: bool,
    restaurant_id: str | None = None,
    restaurant_name: str | None = None,
) -> None:
    """Hard block used by place_order after re-reading the row in its transaction."""
    if is_open:
        return
    label = restaurant_name or restaurant_id or "this restaurant"
    raise GuardrailViolation(
        "restaurant_closed",
        f"{label} is closed, so the order cannot be placed",
        details={"restaurant_id": restaurant_id, "restaurant_name": restaurant_name},
    )


def is_within_open_hours(
    *,
    open_time: dt.time | None,
    close_time: dt.time | None,
    crosses_midnight: bool,
    moment: dt.time,
) -> bool:
    """Evaluate a parsed open_hours window, cross midnight windows included.

    Stored for display and for a future enforcement flag; the default gate stays
    is_open (settings.enforce_open_hours is false).
    """
    if open_time is None or close_time is None:
        return True
    if crosses_midnight:
        return moment >= open_time or moment <= close_time
    return open_time <= moment <= close_time


def restaurant_orderable(
    is_open: bool,
    *,
    enforce_open_hours: bool = False,
    open_time: dt.time | None = None,
    close_time: dt.time | None = None,
    crosses_midnight: bool = False,
    moment: dt.time | None = None,
) -> bool:
    """Whether a restaurant may take an order, honouring the enforcement flag."""
    if not is_open:
        return False
    if not enforce_open_hours or moment is None:
        return True
    return is_within_open_hours(
        open_time=open_time,
        close_time=close_time,
        crosses_midnight=crosses_midnight,
        moment=moment,
    )
