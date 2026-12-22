"""Cart tests: snapshots, merge rules, version bumps, isolation and the cart hash.

Why: the cart is the only mutable state an assistant touches, and the hash of it
is what makes a confirmation single use, so both are asserted directly.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce import carts
from app.commerce.schemas import UserContext
from app.core.errors import AppError

D0001_PRICE = 343
D0056_PRICE = 277
BENGALURU_LAT = 12.9716
BENGALURU_LNG = 77.5946


def context_for(
    user_id: Any,
    *,
    diet: str = "nonveg",
    allergens: tuple[str, ...] = (),
    default_budget_inr: int | None = None,
) -> UserContext:
    """Build the caller context the way phase 2 will from a bearer token."""
    return UserContext(
        user_id=user_id,
        diet=diet,
        allergens=allergens,
        lat=BENGALURU_LAT,
        lng=BENGALURU_LNG,
        city="Bengaluru",
        address_line="12 Residency Road, Bengaluru",
        default_budget_inr=default_budget_inr,
    )


async def test_add_item_starts_a_cart_with_a_snapshot(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user({"diet": "veg"}))
    view = await carts.add_item(db_session, user=user, dish_id="D0001")

    assert view.is_empty is False
    assert view.restaurant_id == "R001"
    assert view.currency == "INR"
    assert view.item_count == 1
    assert view.delivery_fee_inr == 0
    assert view.subtotal_inr == D0001_PRICE
    assert view.total_inr == D0001_PRICE
    line = view.items[0]
    assert line.dish_id == "D0001"
    assert line.name == "Mysore Masala Dosa"
    assert line.unit_price_inr == D0001_PRICE
    assert line.line_total_inr == D0001_PRICE
    assert line.veg_type == "veg"
    assert line.jain_friendly is False


async def test_adding_the_same_dish_merges_the_quantity(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user())
    await carts.add_item(db_session, user=user, dish_id="D0001", quantity=1)
    view = await carts.add_item(db_session, user=user, dish_id="D0001", quantity=2)

    assert view.item_count == 3
    assert len(view.items) == 1
    assert view.items[0].quantity == 3
    assert view.subtotal_inr == D0001_PRICE * 3


async def test_carts_are_isolated_per_user(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user_a = context_for(await make_user())
    user_b = context_for(await make_user())
    view_a = await carts.add_item(db_session, user=user_a, dish_id="D0001")
    view_b = await carts.get_cart(db_session, user=user_b)

    assert view_b.is_empty is True
    assert view_b.cart_id != view_a.cart_id
    assert view_b.items == []
    assert view_b.total_inr == 0
    reloaded_a = await carts.get_cart(db_session, user=user_a)
    assert reloaded_a.item_count == 1


async def test_set_quantity_updates_and_zero_removes(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user())
    await carts.add_item(db_session, user=user, dish_id="D0001", quantity=2)
    updated = await carts.set_cart_item_quantity(
        db_session, user=user, dish_id="D0001", quantity=5
    )
    assert updated.items[0].quantity == 5
    assert updated.subtotal_inr == D0001_PRICE * 5

    removed = await carts.set_cart_item_quantity(
        db_session, user=user, dish_id="D0001", quantity=0
    )
    assert removed.items == []
    assert removed.is_empty is True
    assert removed.restaurant_id is None


async def test_remove_item_and_clear(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user())
    await carts.add_item(db_session, user=user, dish_id="D0001", quantity=1)
    await carts.add_item(db_session, user=user, dish_id="D0010", quantity=1)

    after_remove = await carts.remove_item(db_session, user=user, dish_id="D0001")
    assert [line.dish_id for line in after_remove.items] == ["D0010"]

    cleared = await carts.clear_cart(db_session, user=user)
    assert cleared.is_empty is True
    assert cleared.restaurant_id is None
    assert cleared.total_inr == 0


async def test_totals_are_line_sums_plus_the_configured_delivery_fee(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user())
    await carts.add_item(db_session, user=user, dish_id="D0001", quantity=2)
    view = await carts.add_item(db_session, user=user, dish_id="D0010", quantity=3)

    assert view.subtotal_inr == sum(line.quantity * line.unit_price_inr for line in view.items)
    assert view.delivery_fee_inr == 0
    assert view.total_inr == view.subtotal_inr + view.delivery_fee_inr


async def test_unit_price_snapshot_survives_a_menu_price_edit(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user())
    await carts.add_item(db_session, user=user, dish_id="D0001", quantity=1)
    before = await carts.get_cart(db_session, user=user)

    await db_session.execute(
        text("UPDATE dishes SET price_inr = 999 WHERE id = 'D0001'")
    )
    after = await carts.get_cart(db_session, user=user)

    assert after.items[0].unit_price_inr == D0001_PRICE
    assert after.total_inr == before.total_inr
    assert carts.cart_hash(after.restaurant_id, await carts.load_cart_lines(
        db_session, after.cart_id
    )) == carts.cart_hash(before.restaurant_id, await carts.load_cart_lines(
        db_session, before.cart_id
    ))


@pytest.mark.parametrize("quantity", [0, 21, -1])
async def test_invalid_add_quantity_is_rejected(
    quantity: int,
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user())
    with pytest.raises(AppError) as raised:
        await carts.add_item(db_session, user=user, dish_id="D0001", quantity=quantity)
    assert raised.value.code == "invalid_quantity"
    assert raised.value.http_status == 422


async def test_invalid_set_quantity_is_rejected(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user())
    await carts.add_item(db_session, user=user, dish_id="D0001")
    with pytest.raises(AppError) as raised:
        await carts.set_cart_item_quantity(db_session, user=user, dish_id="D0001", quantity=21)
    assert raised.value.code == "invalid_quantity"


async def test_cross_restaurant_add_conflicts_unless_replaced(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user({"diet": "nonveg"}))
    await carts.add_item(db_session, user=user, dish_id="D0001")

    with pytest.raises(AppError) as raised:
        await carts.add_item(db_session, user=user, dish_id="D0056")
    assert raised.value.code == "cart_restaurant_conflict"
    assert raised.value.http_status == 409
    assert raised.value.details["dish_restaurant_id"] == "R003"

    replaced = await carts.add_item(db_session, user=user, dish_id="D0056", replace_cart=True)
    assert [line.dish_id for line in replaced.items] == ["D0056"]
    assert replaced.restaurant_id == "R003"
    assert replaced.total_inr == D0056_PRICE


async def test_version_increments_on_every_mutation(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user())
    created = await carts.get_cart(db_session, user=user)
    versions = [created.version]
    versions.append((await carts.add_item(db_session, user=user, dish_id="D0001")).version)
    versions.append(
        (await carts.add_item(db_session, user=user, dish_id="D0001", quantity=2)).version
    )
    versions.append(
        (await carts.set_cart_item_quantity(db_session, user=user, dish_id="D0001", quantity=4)).version
    )
    versions.append((await carts.remove_item(db_session, user=user, dish_id="D0001")).version)
    versions.append((await carts.clear_cart(db_session, user=user)).version)

    assert versions == sorted(versions)
    assert len(set(versions)) == len(versions)


async def test_cart_hash_changes_with_content_and_is_stable_on_reread(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user())
    view = await carts.add_item(db_session, user=user, dish_id="D0001", quantity=1)
    lines = await carts.load_cart_lines(db_session, view.cart_id)
    first = carts.cart_hash(view.restaurant_id, lines)
    second = carts.cart_hash(view.restaurant_id, await carts.load_cart_lines(db_session, view.cart_id))
    assert first == second
    assert first.startswith("sha256:")
    assert len(first) == len("sha256:") + 64

    await carts.add_item(db_session, user=user, dish_id="D0001", quantity=1)
    changed = carts.cart_hash(
        view.restaurant_id, await carts.load_cart_lines(db_session, view.cart_id)
    )
    assert changed != first


def test_cart_hash_is_canonical_json_of_the_documented_payload() -> None:
    line = carts.CartLine(
        dish_id="D0001",
        name="Mysore Masala Dosa",
        veg_type="veg",
        jain_friendly=False,
        allergens=(),
        quantity=2,
        unit_price_inr=D0001_PRICE,
        current_price_inr=D0001_PRICE,
        prep_minutes=10,
    )
    payload = {
        "v": 1,
        "restaurant_id": "R001",
        "items": [{"dish_id": "D0001", "quantity": 2, "unit_price_inr": D0001_PRICE}],
    }
    expected = "sha256:" + hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    assert carts.cart_hash("R001", [line]) == expected
    assert carts.cart_hash(None, []) == "sha256:" + hashlib.sha256(
        json.dumps(
            {"v": 1, "restaurant_id": None, "items": []},
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


async def test_unknown_dish_is_rejected(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user())
    with pytest.raises(AppError) as raised:
        await carts.add_item(db_session, user=user, dish_id="D9999")
    assert raised.value.code == "unknown_dish"
    assert raised.value.http_status == 404


async def test_set_quantity_zero_removes_a_line_the_guardrails_would_refuse(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    """Removing an item can only reduce risk, so it must never be blocked.

    The line is inserted with SQL so it exists despite the add-time allergen check,
    which is exactly the state a profile change would leave a real cart in.
    """
    user = context_for(
        await make_user({"diet": "veg", "allergens": ["peanut"]}), allergens=("peanut",)
    )
    cart = await carts.get_or_create_active_cart(db_session, user=user)
    await db_session.execute(
        text(
            "INSERT INTO cart_items (cart_id, dish_id, quantity, unit_price_inr) "
            "VALUES (:cart_id, 'D0010', 1, 228)"
        ),
        {"cart_id": cart.cart_id},
    )
    await db_session.execute(
        text(
            "UPDATE carts SET restaurant_id = 'R001', version = version + 1 "
            "WHERE id = :cart_id"
        ),
        {"cart_id": cart.cart_id},
    )

    removed = await carts.set_cart_item_quantity(
        db_session, user=user, dish_id="D0010", quantity=0
    )
    assert removed.items == []
    assert removed.is_empty is True
    assert removed.restaurant_id is None


async def test_set_quantity_zero_for_a_foreign_restaurant_dish_is_a_no_op(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    """Removing a dish that is not in the cart reports the cart unchanged, no conflict."""
    user = context_for(await make_user({"diet": "veg"}))
    added = await carts.add_item(db_session, user=user, dish_id="D0001")
    unchanged = await carts.set_cart_item_quantity(
        db_session, user=user, dish_id="D0056", quantity=0
    )
    assert [line.dish_id for line in unchanged.items] == ["D0001"]
    assert unchanged.version == added.version
