"""Cart state in Postgres, keyed by user and bound to a single restaurant.

Why Postgres: any client acting as the same user must see the same cart, so the
cart is a row, not session memory. Why the hash: preview_order mints a token over
this exact cart, and any edit changes the hash, which invalidates that token.

Services never commit: the caller owns the transaction, so tests can roll back and
the REST or MCP layer decides when a cart mutation becomes durable.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce.schemas import CartLineView, CartView, UserContext
from app.core import clock
from app.core.config import get_settings
from app.core.errors import AppError
from app.guardrails.checks import (
    GuardrailDish,
    GuardrailProfile,
    cart_warnings,
    check_dish,
)
from app.guardrails.limits import max_cart_quantity, validate_quantity, validate_set_quantity

CART_HASH_VERSION = 1

CART_SELECT = """
SELECT c.id, c.user_id, c.restaurant_id, c.version, c.created_at, c.updated_at,
       r.name AS restaurant_name, r.is_open
FROM carts c
LEFT JOIN restaurants r ON r.id = c.restaurant_id
WHERE c.user_id = :user_id AND c.status = 'active'
"""

LOCK_CART_SQL = """
SELECT id, user_id, status, restaurant_id, version, created_at, updated_at
FROM carts
WHERE id = :cart_id
FOR UPDATE
"""

CART_LINES_SELECT = """
SELECT ci.dish_id, ci.quantity, ci.unit_price_inr,
       d.name, d.veg_type, d.jain_friendly, d.allergens, d.price_inr, d.prep_minutes
FROM cart_items ci
JOIN dishes d ON d.id = ci.dish_id
WHERE ci.cart_id = :cart_id
ORDER BY ci.dish_id
"""


@dataclass(frozen=True, slots=True)
class CartRow:
    """The active cart header without lines."""

    cart_id: uuid.UUID
    user_id: uuid.UUID
    restaurant_id: str | None
    restaurant_name: str | None
    is_open: bool | None
    version: int
    updated_at: dt.datetime
    status: str = "active"


@dataclass(frozen=True, slots=True)
class CartLine:
    """A cart line joined with the dish, including the price snapshot taken at add time."""

    dish_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    allergens: tuple[str, ...]
    quantity: int
    unit_price_inr: int
    current_price_inr: int
    prep_minutes: int

    @property
    def line_total_inr(self) -> int:
        return self.quantity * self.unit_price_inr

    def as_dish(self) -> GuardrailDish:
        return GuardrailDish(
            dish_id=self.dish_id,
            name=self.name,
            veg_type=self.veg_type,
            jain_friendly=self.jain_friendly,
            allergens=self.allergens,
        )

    def as_view(self) -> CartLineView:
        return CartLineView(
            dish_id=self.dish_id,
            name=self.name,
            veg_type=self.veg_type,
            jain_friendly=self.jain_friendly,
            allergens=list(self.allergens),
            quantity=self.quantity,
            unit_price_inr=self.unit_price_inr,
            line_total_inr=self.line_total_inr,
        )


@dataclass(frozen=True, slots=True)
class CartTotals:
    """Money for a cart; delivery fee comes from settings and is added only when non empty."""

    subtotal_inr: int
    delivery_fee_inr: int
    total_inr: int


def profile_of(user: UserContext) -> GuardrailProfile:
    """Project the caller context onto the fields the guardrails are allowed to read."""
    return GuardrailProfile(diet=user.diet, allergens=tuple(user.allergens))


def cart_hash(restaurant_id: str | None, lines: list[CartLine] | tuple[CartLine, ...]) -> str:
    """Canonical cart fingerprint binding content and quoted unit prices.

    Why canonical JSON: preview and place compute it independently, so the bytes
    must be identical regardless of row order or key order.
    """
    items = [
        {
            "dish_id": line.dish_id,
            "quantity": line.quantity,
            "unit_price_inr": line.unit_price_inr,
        }
        for line in sorted(lines, key=lambda line: line.dish_id)
    ]
    payload = {
        "v": CART_HASH_VERSION,
        "restaurant_id": restaurant_id,
        "items": items,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def cart_totals(lines: list[CartLine] | tuple[CartLine, ...]) -> CartTotals:
    """Line sums plus the configured delivery fee; an empty cart costs nothing."""
    subtotal = sum(line.line_total_inr for line in lines)
    fee = get_settings().delivery_fee_inr if lines else 0
    return CartTotals(subtotal_inr=subtotal, delivery_fee_inr=fee, total_inr=subtotal + fee)


def _row_to_cart(row: Any) -> CartRow:
    return CartRow(
        cart_id=row.id,
        user_id=row.user_id,
        restaurant_id=row.restaurant_id,
        restaurant_name=row.restaurant_name,
        is_open=row.is_open,
        version=row.version,
        updated_at=row.updated_at,
    )


async def load_active_cart(session: AsyncSession, *, user: UserContext) -> CartRow | None:
    """The current active cart for a user, or None when they have never added anything."""
    row = (
        await session.execute(text(CART_SELECT), {"user_id": user.require_user_id()})
    ).first()
    return _row_to_cart(row) if row is not None else None


async def get_or_create_active_cart(session: AsyncSession, *, user: UserContext) -> CartRow:
    """Create the user's active cart on demand, safe against a concurrent insert."""
    user_id = user.require_user_id()
    existing = await load_active_cart(session, user=user)
    if existing is not None:
        return existing
    now = clock.now()
    await session.execute(
        text(
            "INSERT INTO carts (user_id, status, version, created_at, updated_at) "
            "VALUES (:user_id, 'active', 1, :now, :now) ON CONFLICT DO NOTHING"
        ),
        {"user_id": user_id, "now": now},
    )
    created = await load_active_cart(session, user=user)
    if created is None:
        raise AppError("cart_unavailable", "the active cart could not be created")
    return created


async def lock_cart(session: AsyncSession, cart_id: uuid.UUID) -> CartRow | None:
    """Lock one cart row so two placements cannot both consume it.

    Why lock by id and not by status: the loser must still see its own cart and its
    status, so it can report the token as consumed rather than as a changed cart,
    and every placement acquires the cart before any confirmation row.
    """
    row = (
        await session.execute(text(LOCK_CART_SQL), {"cart_id": cart_id})
    ).first()
    if row is None:
        return None
    return CartRow(
        cart_id=row.id,
        user_id=row.user_id,
        restaurant_id=row.restaurant_id,
        restaurant_name=None,
        is_open=None,
        version=row.version,
        updated_at=row.updated_at,
        status=row.status,
    )


async def load_cart_lines(session: AsyncSession, cart_id: uuid.UUID) -> list[CartLine]:
    """Read the cart lines with the dishes they point at, ordered by dish id."""
    rows = (await session.execute(text(CART_LINES_SELECT), {"cart_id": cart_id})).all()
    return [
        CartLine(
            dish_id=row.dish_id,
            name=row.name,
            veg_type=row.veg_type,
            jain_friendly=row.jain_friendly,
            allergens=tuple(row.allergens),
            quantity=row.quantity,
            unit_price_inr=row.unit_price_inr,
            current_price_inr=row.price_inr,
            prep_minutes=row.prep_minutes,
        )
        for row in rows
    ]


async def load_cart_dishes(session: AsyncSession, cart_id: uuid.UUID) -> list[GuardrailDish]:
    """Dish snapshots for guardrail re-validation of a whole cart."""
    return [line.as_dish() for line in await load_cart_lines(session, cart_id)]


async def build_cart_view(
    session: AsyncSession, cart: CartRow, lines: list[CartLine] | None = None
) -> CartView:
    """Assemble the payload a client renders, warnings included."""
    resolved = lines if lines is not None else await load_cart_lines(session, cart.cart_id)
    totals = cart_totals(resolved)
    return CartView(
        cart_id=cart.cart_id,
        restaurant_id=cart.restaurant_id,
        restaurant_name=cart.restaurant_name,
        is_open=cart.is_open,
        items=[line.as_view() for line in resolved],
        item_count=sum(line.quantity for line in resolved),
        subtotal_inr=totals.subtotal_inr,
        delivery_fee_inr=totals.delivery_fee_inr,
        total_inr=totals.total_inr,
        is_empty=not resolved,
        version=cart.version,
        updated_at=cart.updated_at,
        warnings=cart_warnings(
            restaurant_is_open=cart.is_open is not False,
            restaurant_id=cart.restaurant_id,
            restaurant_name=cart.restaurant_name,
        ),
    )


async def get_cart(session: AsyncSession, *, user: UserContext) -> CartView:
    """The cart read path; creates an empty cart so the first view has an id."""
    cart = await get_or_create_active_cart(session, user=user)
    return await build_cart_view(session, cart)


async def _load_dish(
    session: AsyncSession, dish_id: str, *, require_available: bool = True
) -> Any:
    row = (
        await session.execute(
            text(
                "SELECT id, restaurant_id, name, veg_type, jain_friendly, allergens, "
                "price_inr, is_available FROM dishes WHERE id = :dish_id"
            ),
            {"dish_id": dish_id},
        )
    ).first()
    if row is None:
        raise AppError(
            "unknown_dish",
            f"no dish with id {dish_id}",
            details={"dish_id": dish_id},
        )
    if require_available and not row.is_available:
        raise AppError(
            "unknown_dish",
            f"dish {dish_id} is not currently available",
            details={"dish_id": dish_id},
        )
    return row


async def _touch_cart(
    session: AsyncSession, cart_id: uuid.UUID, *, restaurant_id: str | None
) -> None:
    """Record a mutation: version increments and updated_at moves with the app clock."""
    await session.execute(
        text(
            "UPDATE carts SET version = version + 1, updated_at = :now, "
            "restaurant_id = :restaurant_id WHERE id = :cart_id"
        ),
        {"cart_id": cart_id, "now": clock.now(), "restaurant_id": restaurant_id},
    )


async def _reload_view(session: AsyncSession, *, user: UserContext) -> CartView:
    cart = await get_or_create_active_cart(session, user=user)
    return await build_cart_view(session, cart)


async def add_item(
    session: AsyncSession,
    *,
    user: UserContext,
    dish_id: str,
    quantity: int = 1,
    set_quantity: int | None = None,
    replace_cart: bool = False,
) -> CartView:
    """Add or set a line, enforcing quantity, allergen, diet and single restaurant rules.

    A closed restaurant is allowed here on purpose: the user may build a cart and
    sees the warning, while place_order is the hard gate (Q4).
    """
    ceiling = max_cart_quantity()
    if set_quantity is not None:
        validate_set_quantity(set_quantity, maximum=ceiling)
    validate_quantity(quantity, maximum=ceiling)

    # Why a removal skip: taking an item out can only reduce risk, so a line that now
    # violates a profile (or belongs to another restaurant) must still be removable.
    is_removal = set_quantity == 0

    dish = await _load_dish(session, dish_id, require_available=not is_removal)
    cart = await get_or_create_active_cart(session, user=user)
    lines = await load_cart_lines(session, cart.cart_id)

    incoming = GuardrailDish(
        dish_id=dish.id,
        name=dish.name,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        allergens=tuple(dish.allergens),
    )
    if not is_removal:
        check_dish(incoming, profile_of(user))

    target_restaurant = dish.restaurant_id
    existing_line = next((line for line in lines if line.dish_id == dish_id), None)

    if not is_removal and cart.restaurant_id is not None and cart.restaurant_id != target_restaurant:
        if not replace_cart:
            raise AppError(
                "cart_restaurant_conflict",
                "the cart already holds dishes from another restaurant; "
                "send replace_cart=true to start over",
                details={
                    "cart_restaurant_id": cart.restaurant_id,
                    "dish_restaurant_id": target_restaurant,
                },
            )
        await session.execute(
            text("DELETE FROM cart_items WHERE cart_id = :cart_id"), {"cart_id": cart.cart_id}
        )
        lines = []
        existing_line = None

    desired = set_quantity if set_quantity is not None else None
    if desired is None:
        current = existing_line.quantity if existing_line is not None else 0
        desired = current + quantity
        if desired > ceiling:
            raise AppError(
                "invalid_quantity",
                f"a single line cannot hold more than {ceiling} units of {dish_id}",
                details={"dish_id": dish_id, "quantity": desired, "max": ceiling},
            )

    now = clock.now()
    if desired == 0:
        if existing_line is None:
            # Nothing to remove: report the cart unchanged instead of bumping a version.
            return await build_cart_view(session, cart, lines)
        await session.execute(
            text("DELETE FROM cart_items WHERE cart_id = :cart_id AND dish_id = :dish_id"),
            {"cart_id": cart.cart_id, "dish_id": dish_id},
        )
    elif existing_line is not None:
        await session.execute(
            text(
                "UPDATE cart_items SET quantity = :quantity, updated_at = :now "
                "WHERE cart_id = :cart_id AND dish_id = :dish_id"
            ),
            {
                "cart_id": cart.cart_id,
                "dish_id": dish_id,
                "quantity": desired,
                "now": now,
            },
        )
    else:
        await session.execute(
            text(
                "INSERT INTO cart_items (cart_id, dish_id, quantity, unit_price_inr, "
                "added_at, updated_at) VALUES (:cart_id, :dish_id, :quantity, "
                ":unit_price_inr, :now, :now)"
            ),
            {
                "cart_id": cart.cart_id,
                "dish_id": dish_id,
                "quantity": desired,
                "unit_price_inr": dish.price_inr,
                "now": now,
            },
        )

    remaining = await load_cart_lines(session, cart.cart_id)
    await _touch_cart(
        session,
        cart.cart_id,
        restaurant_id=target_restaurant if remaining else None,
    )
    return await _reload_view(session, user=user)


async def set_cart_item_quantity(
    session: AsyncSession, *, user: UserContext, dish_id: str, quantity: int
) -> CartView:
    """Edit one line, where 0 removes it; the add path shares the same storage rules."""
    return await add_item(session, user=user, dish_id=dish_id, set_quantity=quantity)


async def remove_item(session: AsyncSession, *, user: UserContext, dish_id: str) -> CartView:
    """Delete one line; removing an absent line is a no-op for idempotent clients."""
    cart = await get_or_create_active_cart(session, user=user)
    result = await session.execute(
        text("DELETE FROM cart_items WHERE cart_id = :cart_id AND dish_id = :dish_id"),
        {"cart_id": cart.cart_id, "dish_id": dish_id},
    )
    if result.rowcount:
        remaining = await load_cart_lines(session, cart.cart_id)
        await _touch_cart(
            session, cart.cart_id, restaurant_id=cart.restaurant_id if remaining else None
        )
    return await _reload_view(session, user=user)


async def clear_cart(session: AsyncSession, *, user: UserContext) -> CartView:
    """Empty the cart and drop the restaurant binding so any restaurant may follow."""
    cart = await get_or_create_active_cart(session, user=user)
    await session.execute(
        text("DELETE FROM cart_items WHERE cart_id = :cart_id"), {"cart_id": cart.cart_id}
    )
    await _touch_cart(session, cart.cart_id, restaurant_id=None)
    return await _reload_view(session, user=user)


async def mark_cart_converted(session: AsyncSession, cart_id: uuid.UUID) -> CartRow:
    """Retire a cart once it became an order, then open a fresh empty active cart.

    Why a new empty cart: the next add must not inherit the placed items, and the
    partial unique index allows exactly one active cart per user.
    """
    user_id = (
        await session.execute(
            text("UPDATE carts SET status = 'converted', updated_at = :now WHERE id = :cart_id "
                 "RETURNING user_id"),
            {"cart_id": cart_id, "now": clock.now()},
        )
    ).scalar_one()
    now = clock.now()
    created = (
        await session.execute(
            text(
                "INSERT INTO carts (user_id, status, version, created_at, updated_at) "
                "VALUES (:user_id, 'active', 1, :now, :now) RETURNING id, user_id, version, "
                "created_at, updated_at"
            ),
            {"user_id": user_id, "now": now},
        )
    ).one()
    return CartRow(
        cart_id=created.id,
        user_id=created.user_id,
        restaurant_id=None,
        restaurant_name=None,
        is_open=None,
        version=created.version,
        updated_at=created.updated_at,
    )
