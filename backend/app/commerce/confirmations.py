"""Confirmation records: the single use capability token behind place_order.

Why this is code and not a prompt rule: "no order without explicit confirmation"
must survive a jailbroken or injected model, so preview_order mints a row and
place_order may only proceed through one conditional UPDATE that is bound to the
user, the expiry, the consumption flag and the current cart hash.

Services never commit; the caller owns the transaction.
"""

from __future__ import annotations

import datetime as dt
import json
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce import carts
from app.commerce.carts import CartLine, CartRow, CartTotals, profile_of
from app.commerce.restaurants import RestaurantRow, load_restaurant_row
from app.commerce.schemas import ConfirmationView, UserContext
from app.core import clock
from app.core.config import get_settings
from app.core.errors import AppError
from app.guardrails.availability import ensure_restaurant_open
from app.guardrails.checks import cart_warnings, check_cart
from app.guardrails.limits import budget_threshold_inr, ensure_budget_disclosed, is_over_budget

CONFIRMATION_SELECT = """
SELECT id, user_id, cart_hash, subtotal_inr, total_inr, over_budget_disclosed,
       items_snapshot, expires_at, consumed, consumed_at, order_id, created_at
FROM confirmations
WHERE id = :confirmation_id
"""


@dataclass(frozen=True, slots=True)
class ConfirmationRow:
    """A minted confirmation as stored, before any status is inferred."""

    confirmation_id: uuid.UUID
    user_id: uuid.UUID
    cart_hash: str
    subtotal_inr: int
    total_inr: int
    over_budget_disclosed: bool
    items_snapshot: list[dict[str, Any]]
    expires_at: dt.datetime
    consumed: bool
    consumed_at: dt.datetime | None
    order_id: uuid.UUID | None
    created_at: dt.datetime


@dataclass(frozen=True, slots=True)
class Consumption:
    """Everything place_order needs after the token was validated and consumed."""

    confirmation: ConfirmationRow
    cart: CartRow
    lines: list[CartLine]
    restaurant: RestaurantRow
    totals: CartTotals


def parse_confirmation_id(confirmation_id: str | None) -> uuid.UUID:
    """Parse the token, treating anything unusable as an unknown confirmation."""
    if not confirmation_id:
        raise AppError(
            "confirmation_required",
            "placing an order requires a confirmation id from preview_order",
            details={"confirmation_id": confirmation_id},
        )
    try:
        return uuid.UUID(str(confirmation_id))
    except (ValueError, AttributeError, TypeError) as exc:
        raise AppError(
            "confirmation_not_found",
            "no confirmation matches that id",
            details={"confirmation_id": str(confirmation_id)},
        ) from exc


def _row_to_confirmation(row: Any) -> ConfirmationRow:
    snapshot = row.items_snapshot
    if isinstance(snapshot, str):
        snapshot = json.loads(snapshot)
    return ConfirmationRow(
        confirmation_id=row.id,
        user_id=row.user_id,
        cart_hash=row.cart_hash,
        subtotal_inr=row.subtotal_inr,
        total_inr=row.total_inr,
        over_budget_disclosed=row.over_budget_disclosed,
        items_snapshot=list(snapshot or []),
        expires_at=row.expires_at,
        consumed=row.consumed,
        consumed_at=row.consumed_at,
        order_id=row.order_id,
        created_at=row.created_at,
    )


def _snapshot(lines: list[CartLine]) -> list[dict[str, Any]]:
    """Freeze the priced cart so the confirmation shows exactly what was disclosed."""
    return [
        {
            "dish_id": line.dish_id,
            "name": line.name,
            "veg_type": line.veg_type,
            "jain_friendly": line.jain_friendly,
            "allergens": list(line.allergens),
            "quantity": line.quantity,
            "unit_price_inr": line.unit_price_inr,
            "line_total_inr": line.line_total_inr,
        }
        for line in sorted(lines, key=lambda item: item.dish_id)
    ]


async def _cart_restaurant(session: AsyncSession, cart: CartRow) -> RestaurantRow:
    if cart.restaurant_id is None:
        raise AppError("cart_empty", "the cart has no items to order")
    return await load_restaurant_row(session, cart.restaurant_id)


def _check_cart_guardrails(
    lines: list[CartLine], restaurant: RestaurantRow, user: UserContext
) -> None:
    """Re-run allergen, diet and closed checks over the whole cart before any mint."""
    check_cart([line.as_dish() for line in lines], profile_of(user))
    ensure_restaurant_open(
        is_open=restaurant.is_open,
        restaurant_id=restaurant.restaurant_id,
        restaurant_name=restaurant.name,
    )


async def preview_order(session: AsyncSession, *, user: UserContext) -> ConfirmationView:
    """Price the cart, re-check every guardrail and mint a five minute token."""
    user.require_user_id()
    cart = await carts.get_or_create_active_cart(session, user=user)
    lines = await carts.load_cart_lines(session, cart.cart_id)
    if not lines:
        raise AppError("cart_empty", "the cart is empty, so there is nothing to confirm")
    restaurant = await _cart_restaurant(session, cart)
    _check_cart_guardrails(lines, restaurant, user)

    totals = carts.cart_totals(lines)
    threshold = budget_threshold_inr()
    now = clock.now()
    expires_at = now + dt.timedelta(seconds=get_settings().confirmation_ttl_seconds)
    cart_hash = carts.cart_hash(cart.restaurant_id, lines)
    over_budget = is_over_budget(totals.total_inr, threshold=threshold)
    snapshot = _snapshot(lines)

    confirmation_id = (
        await session.execute(
            text(
                "INSERT INTO confirmations (user_id, cart_hash, subtotal_inr, total_inr, "
                "over_budget_disclosed, items_snapshot, expires_at, consumed, created_at) "
                "VALUES (:user_id, :cart_hash, :subtotal_inr, :total_inr, "
                ":over_budget_disclosed, CAST(:items_snapshot AS jsonb), :expires_at, "
                "false, :created_at) RETURNING id"
            ),
            {
                "user_id": user.user_id,
                "cart_hash": cart_hash,
                "subtotal_inr": totals.subtotal_inr,
                "total_inr": totals.total_inr,
                "over_budget_disclosed": over_budget,
                "items_snapshot": json.dumps(snapshot),
                "expires_at": expires_at,
                "created_at": now,
            },
        )
    ).scalar_one()

    return ConfirmationView(
        confirmation_id=confirmation_id,
        cart_hash=cart_hash,
        restaurant_id=cart.restaurant_id,
        restaurant_name=restaurant.name,
        items=[line.as_view() for line in lines],
        item_count=sum(line.quantity for line in lines),
        subtotal_inr=totals.subtotal_inr,
        delivery_fee_inr=totals.delivery_fee_inr,
        total_inr=totals.total_inr,
        over_2000=over_budget,
        over_budget_disclosed=over_budget,
        budget_threshold_inr=threshold,
        expires_at=expires_at,
        warnings=cart_warnings(
            restaurant_is_open=restaurant.is_open,
            restaurant_id=restaurant.restaurant_id,
            restaurant_name=restaurant.name,
        ),
    )


async def _fetch_confirmation(
    session: AsyncSession, confirmation_id: uuid.UUID
) -> ConfirmationRow:
    """Read the record without a lock, so the documented refusal order comes first."""
    row = (
        await session.execute(
            text(CONFIRMATION_SELECT), {"confirmation_id": confirmation_id}
        )
    ).first()
    if row is None:
        raise AppError(
            "confirmation_not_found",
            "no confirmation matches that id",
            details={"confirmation_id": str(confirmation_id)},
        )
    return _row_to_confirmation(row)


def _ensure_usable(
    confirmation: ConfirmationRow, *, user_id: uuid.UUID, now: dt.datetime
) -> None:
    """Ownership, expiry and consumption checks, in the frozen order."""
    if confirmation.user_id != user_id:
        raise AppError(
            "confirmation_not_found",
            "no confirmation matches that id",
            details={"confirmation_id": str(confirmation.confirmation_id)},
        )
    if now >= confirmation.expires_at:
        raise AppError(
            "confirmation_expired",
            "this confirmation has expired, call preview_order again",
            details={
                "confirmation_id": str(confirmation.confirmation_id),
                "expires_at": confirmation.expires_at.isoformat(),
            },
        )
    if confirmation.consumed:
        raise AppError(
            "confirmation_consumed",
            "this confirmation was already used",
            details={"confirmation_id": str(confirmation.confirmation_id)},
        )


async def _lock_confirmation(
    session: AsyncSession, confirmation_id: uuid.UUID
) -> ConfirmationRow:
    """Read the record with FOR UPDATE so two place_order calls cannot both pass."""
    row = (
        await session.execute(
            text(CONFIRMATION_SELECT + " FOR UPDATE"),
            {"confirmation_id": confirmation_id},
        )
    ).first()
    if row is None:
        raise AppError(
            "confirmation_not_found",
            "no confirmation matches that id",
            details={"confirmation_id": str(confirmation_id)},
        )
    return _row_to_confirmation(row)


async def validate_and_consume(
    session: AsyncSession, *, user: UserContext, confirmation_id: str
) -> Consumption:
    """Run the frozen validation order and consume the token in one transaction.

    Why this order: a foreign id and a missing id share one answer (anti
    enumeration), expiry is checked before consumption, and the cart hash is
    checked before any guardrail so a changed cart reports a mismatch. On success
    every other live confirmation of the caller is consumed too.
    """
    user_id = user.require_user_id()
    token = parse_confirmation_id(confirmation_id)
    now = clock.now()

    # Phase one reads without a lock so a bad token reports not found, then expired,
    # then consumed, exactly as documented, even if the cart has also changed.
    confirmation = await _fetch_confirmation(session, token)
    _ensure_usable(confirmation, user_id=user_id, now=now)

    # Phase two acquires locks in one order for every caller, cart first and the
    # confirmation rows second, so two placements can never deadlock each other.
    cart = await carts.get_or_create_active_cart(session, user=user)
    locked = await carts.lock_cart(session, cart.cart_id)
    if locked is None:
        raise AppError(
            "confirmation_cart_mismatch",
            "the cart changed after this confirmation was minted, call preview_order again",
            details={"confirmation_id": str(token)},
        )
    cart = locked
    confirmation = await _lock_confirmation(session, token)
    _ensure_usable(confirmation, user_id=user_id, now=now)
    if cart.status != "active":
        raise AppError(
            "confirmation_cart_mismatch",
            "the cart this confirmation was minted for is no longer active, "
            "call preview_order again",
            details={"confirmation_id": str(token)},
        )
    lines = await carts.load_cart_lines(session, cart.cart_id)
    fresh_hash = carts.cart_hash(cart.restaurant_id, lines)
    if confirmation.cart_hash != fresh_hash:
        raise AppError(
            "confirmation_cart_mismatch",
            "the cart changed after this confirmation was minted, call preview_order again",
            details={"confirmation_id": str(token)},
        )
    if not lines:
        raise AppError("cart_empty", "the cart is empty, so there is nothing to order")

    restaurant = await _cart_restaurant(session, cart)
    _check_cart_guardrails(lines, restaurant, user)

    totals = carts.cart_totals(lines)
    ensure_budget_disclosed(
        total_inr=totals.total_inr,
        over_budget_disclosed=confirmation.over_budget_disclosed,
        confirmation_id=str(token),
    )

    consumed_id = (
        await session.execute(
            text(
                "UPDATE confirmations SET consumed = true, consumed_at = :now "
                "WHERE id = :confirmation_id AND user_id = :user_id AND consumed = false "
                "AND expires_at > :now AND cart_hash = :cart_hash RETURNING id"
            ),
            {
                "confirmation_id": token,
                "user_id": user_id,
                "now": now,
                "cart_hash": fresh_hash,
            },
        )
    ).scalar_one_or_none()
    if consumed_id is None:
        raise AppError(
            "confirmation_consumed",
            "this confirmation is no longer usable, call preview_order again",
            details={"confirmation_id": str(token)},
        )

    # Why retire siblings: a second confirmation minted before this order would
    # otherwise be replayable against a rebuilt identical cart, which the hash
    # cannot distinguish, and would place a second order from one intent.
    await session.execute(
        text(
            "UPDATE confirmations SET consumed = true, consumed_at = :now "
            "WHERE user_id = :user_id AND consumed = false AND id != :confirmation_id"
        ),
        {"user_id": user_id, "now": now, "confirmation_id": token},
    )

    return Consumption(
        confirmation=confirmation,
        cart=cart,
        lines=lines,
        restaurant=restaurant,
        totals=totals,
    )


async def link_order(
    session: AsyncSession, *, confirmation_id: uuid.UUID, order_id: uuid.UUID
) -> None:
    """Point the consumed confirmation at the order it produced, for audit."""
    await session.execute(
        text("UPDATE confirmations SET order_id = :order_id WHERE id = :confirmation_id"),
        {"order_id": order_id, "confirmation_id": confirmation_id},
    )
