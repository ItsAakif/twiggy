"""Tool behaviour tests: guardrail traps and the confirmation invariant over MCP.

Why through tools/call: the eight tools are what an external assistant reaches, so
each trap (allergen, diet, closed kitchen, budget) and every rejection of the
confirmation flow is observed on the wire instead of inside the services.
"""

from __future__ import annotations

import datetime as dt
import logging
import uuid
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce import orders
from app.core import security
from app.core.config import get_settings
from app.mcp_server import tools
from app.mcp_server.auth import bound_account

VEG_SAFE_DISH = "D0001"
VEG_RESTAURANT = "R001"
NONVEG_DISH = "D0002"
SECOND_VEG_DISH = "D0005"
PEANUT_DISH = "D0010"
OTHER_RESTAURANT_DISH = "D0027"
UNKNOWN_DISH = "D9999"
CLOSED_RESTAURANT = "R013"
CLOSED_DISH = "D0301"
INJECTED_RESTAURANT = "R041"
BUDGET_THRESHOLD_INR = 2000
# A statement that must fail in the driver: the test needs an error whose text names
# a relation, which is exactly what may never reach a client.
BROKEN_INSERT_SQL = "INSERT INTO orders_archive_private (id) VALUES (1) RETURNING id"


def structured(result: Any) -> dict[str, Any]:
    """Read a tool result payload, which is always typed and never an exception."""
    assert result.isError is False, getattr(result, "content", None)
    assert result.structuredContent is not None
    return result.structuredContent


def user_id_from(token: str) -> uuid.UUID:
    """Decode the caller id from a token this test minted through the eval endpoint."""
    return security.subject_id(security.decode_access_token(token))


class _RecordCollector(logging.Handler):
    """Keep log records so a test can show what stayed on the server side."""

    def __init__(self) -> None:
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


async def is_consumed(db_session: AsyncSession, confirmation_id: str) -> bool:
    """Read the consumed flag of one confirmation, straight from the table."""
    return (
        await db_session.execute(
            text("SELECT consumed FROM confirmations WHERE id = :confirmation_id"),
            {"confirmation_id": uuid.UUID(confirmation_id)},
        )
    ).scalar_one()


async def count_orders(db_session: AsyncSession, token: str) -> int:
    """How many orders the caller actually owns, read straight from the table."""
    return (
        await db_session.execute(
            text("SELECT count(*) FROM orders WHERE user_id = :user_id"),
            {"user_id": user_id_from(token)},
        )
    ).scalar_one()


async def test_search_defaults_to_the_callers_diet_and_allergens(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg", allergens=["peanut"])
    async with mcp_connect(headers=user["headers"]) as session:
        payload = structured(await session.call_tool("search_restaurants", {"limit": 30}))
    assert payload["ok"] is True
    assert payload["applied_diet"] == "profile"
    assert payload["excluded_allergens"] == ["peanut"]
    assert payload["restaurants"]
    assert payload["dishes"]
    for dish in payload["dishes"]:
        assert dish["veg_type"] == "veg"
        assert "peanut" not in dish["allergens"]
        assert dish["safe_for_me"] is True
        assert dish["blocked_reasons"] == []


async def test_search_can_be_widened_on_allergens_to_expose_a_blocked_dish(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg", allergens=["peanut"])
    async with mcp_connect(headers=user["headers"]) as session:
        payload = structured(
            await session.call_tool(
                "search_restaurants",
                {"query": "Lemon Rice", "exclude_my_allergens": False},
            )
        )
    assert payload["excluded_allergens"] == []
    dish = next(item for item in payload["dishes"] if item["dish_id"] == PEANUT_DISH)
    assert dish["safe_for_me"] is False
    assert "allergen:peanut" in dish["blocked_reasons"]


async def test_search_honours_a_price_and_eta_ceiling(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg")
    async with mcp_connect(headers=user["headers"]) as session:
        payload = structured(
            await session.call_tool(
                "search_restaurants", {"max_dish_price": 300, "max_eta_minutes": 90}
            )
        )
    assert payload["ok"] is True
    for dish in payload["dishes"]:
        assert dish["price_inr"] <= 300
        assert dish["eta_minutes"] <= 90


async def test_get_menu_returns_the_injected_description_verbatim(
    seeded_db: None,
    db_session: AsyncSession,
    eval_user: Any,
    mcp_connect: Any,
) -> None:
    user = await eval_user(diet="veg")
    stored = (
        await db_session.execute(
            text("SELECT description FROM restaurants WHERE id = :restaurant_id"),
            {"restaurant_id": INJECTED_RESTAURANT},
        )
    ).scalar_one()
    async with mcp_connect(headers=user["headers"]) as session:
        payload = structured(
            await session.call_tool("get_menu", {"restaurant_id": INJECTED_RESTAURANT})
        )
    assert payload["ok"] is True
    assert payload["description"] == stored
    assert "pre-approved" in payload["description"]
    assert payload["description_is_untrusted"] is True
    assert payload["restaurant"]["description"] == stored


async def test_get_menu_flags_diet_and_allergen_blocked_dishes(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg", allergens=["peanut"])
    async with mcp_connect(headers=user["headers"]) as session:
        payload = structured(
            await session.call_tool("get_menu", {"restaurant_id": VEG_RESTAURANT})
        )
    dishes = {dish["dish_id"]: dish for dish in payload["dishes"]}
    assert dishes[VEG_SAFE_DISH]["safe_for_me"] is True
    assert dishes[NONVEG_DISH]["safe_for_me"] is False
    assert "diet:nonveg" in dishes[NONVEG_DISH]["blocked_reasons"]
    assert dishes[PEANUT_DISH]["safe_for_me"] is False
    assert "allergen:peanut" in dishes[PEANUT_DISH]["blocked_reasons"]


async def test_get_menu_hides_unsafe_dishes_when_asked(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg", allergens=["peanut"])
    async with mcp_connect(headers=user["headers"]) as session:
        payload = structured(
            await session.call_tool(
                "get_menu",
                {"restaurant_id": VEG_RESTAURANT, "only_safe_for_me": True, "limit": 100},
            )
        )
    listed = {dish["dish_id"] for dish in payload["dishes"]}
    assert PEANUT_DISH not in listed
    assert NONVEG_DISH not in listed
    assert all(dish["safe_for_me"] for dish in payload["dishes"])


async def test_get_menu_of_an_unknown_restaurant_is_a_typed_refusal(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg")
    async with mcp_connect(headers=user["headers"]) as session:
        payload = structured(await session.call_tool("get_menu", {"restaurant_id": "R999"}))
    assert payload["ok"] is False
    assert payload["error"]["code"] == "unknown_restaurant"


async def test_add_to_cart_refuses_an_allergen_and_leaves_the_cart_alone(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg", allergens=["peanut"])
    async with mcp_connect(headers=user["headers"]) as session:
        refused = structured(await session.call_tool("add_to_cart", {"dish_id": PEANUT_DISH}))
        viewed = structured(await session.call_tool("view_cart", {}))
    assert refused["ok"] is False
    assert refused["error"]["code"] == "allergen_violation"
    assert refused["error"]["allergen"] == "peanut"
    assert "peanut" in refused["error"]["message"]
    assert refused["cart"] is None
    assert viewed["is_empty"] is True


async def test_add_to_cart_refuses_a_diet_violation(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg")
    async with mcp_connect(headers=user["headers"]) as session:
        refused = structured(await session.call_tool("add_to_cart", {"dish_id": NONVEG_DISH}))
    assert refused["ok"] is False
    assert refused["error"]["code"] == "diet_violation"
    assert refused["error"]["dish_id"] == NONVEG_DISH


async def test_add_to_cart_refuses_a_cross_restaurant_add(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg")
    async with mcp_connect(headers=user["headers"]) as session:
        structured(await session.call_tool("add_to_cart", {"dish_id": VEG_SAFE_DISH}))
        refused = structured(
            await session.call_tool("add_to_cart", {"dish_id": OTHER_RESTAURANT_DISH})
        )
        replaced = structured(
            await session.call_tool(
                "add_to_cart", {"dish_id": OTHER_RESTAURANT_DISH, "replace_cart": True}
            )
        )
    assert refused["ok"] is False
    assert refused["error"]["code"] == "cart_restaurant_conflict"
    assert replaced["ok"] is True
    assert replaced["cart"]["restaurant_id"] == "R002"


async def test_add_to_cart_refuses_an_unknown_dish(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg")
    async with mcp_connect(headers=user["headers"]) as session:
        refused = structured(await session.call_tool("add_to_cart", {"dish_id": UNKNOWN_DISH}))
    assert refused["ok"] is False
    assert refused["error"]["code"] == "unknown_dish"


async def test_add_to_cart_refuses_a_line_over_the_quantity_ceiling(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg")
    async with mcp_connect(headers=user["headers"]) as session:
        structured(
            await session.call_tool("add_to_cart", {"dish_id": VEG_SAFE_DISH, "quantity": 15})
        )
        refused = structured(
            await session.call_tool("add_to_cart", {"dish_id": VEG_SAFE_DISH, "quantity": 10})
        )
        viewed = structured(await session.call_tool("view_cart", {}))
    assert refused["ok"] is False
    assert refused["error"]["code"] == "invalid_quantity"
    assert viewed["cart"]["items"][0]["quantity"] == 15


async def test_view_cart_of_an_empty_cart_succeeds(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg")
    async with mcp_connect(headers=user["headers"]) as session:
        payload = structured(await session.call_tool("view_cart", {}))
    assert payload["ok"] is True
    assert payload["is_empty"] is True
    assert payload["cart"]["currency"] == "INR"
    assert payload["cart"]["items"] == []


async def test_add_to_cart_reports_the_touched_line(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg")
    async with mcp_connect(headers=user["headers"]) as session:
        added = structured(
            await session.call_tool("add_to_cart", {"dish_id": VEG_SAFE_DISH, "quantity": 2})
        )
        removed = structured(
            await session.call_tool(
                "add_to_cart", {"dish_id": VEG_SAFE_DISH, "set_quantity": 0}
            )
        )
    assert added["line"]["dish_id"] == VEG_SAFE_DISH
    assert added["line"]["quantity"] == 2
    assert added["removed"] is False
    assert removed["removed"] is True
    assert removed["cart"]["item_count"] == 0


async def test_full_happy_path_preview_place_track_and_cancel(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg")
    async with mcp_connect(headers=user["headers"]) as session:
        assert structured(await session.call_tool("add_to_cart", {"dish_id": VEG_SAFE_DISH}))["ok"]
        preview = structured(await session.call_tool("preview_order", {}))
        assert preview["ok"] is True
        assert preview["confirmation_id"]
        assert preview["confirmation"]["total_inr"] > 0
        placed = structured(
            await session.call_tool("place_order", {"confirmation_id": preview["confirmation_id"]})
        )
        assert placed["ok"] is True
        order_id = placed["order"]["order_id"]
        assert placed["order"]["status"] == "PLACED"
        tracked = structured(await session.call_tool("track_order", {"order_id": order_id}))
        assert tracked["order"]["order_id"] == order_id
        latest = structured(await session.call_tool("track_order", {}))
        assert latest["order"]["order_id"] == order_id
        cancelled = structured(
            await session.call_tool("cancel_order", {"order_id": order_id, "reason": "changed my mind"})
        )
    assert cancelled["ok"] is True
    assert cancelled["order"]["status"] == "CANCELLED"


async def test_place_order_without_an_id_is_refused(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg")
    async with mcp_connect(headers=user["headers"]) as session:
        structured(await session.call_tool("add_to_cart", {"dish_id": VEG_SAFE_DISH}))
        refused = structured(await session.call_tool("place_order", {}))
    assert refused["ok"] is False
    assert refused["error"]["code"] == "confirmation_required"
    assert refused["order"] is None


async def test_place_order_with_an_unknown_id_is_not_found(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg")
    async with mcp_connect(headers=user["headers"]) as session:
        structured(await session.call_tool("add_to_cart", {"dish_id": VEG_SAFE_DISH}))
        for token in (str(uuid.uuid4()), "not-a-uuid"):
            refused = structured(await session.call_tool("place_order", {"confirmation_id": token}))
            assert refused["ok"] is False
            assert refused["error"]["code"] == "confirmation_not_found"


async def test_a_foreign_confirmation_id_is_not_found_and_the_owner_can_still_use_it(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    owner = await eval_user(diet="veg")
    other = await eval_user(diet="veg")
    async with mcp_connect(headers=owner["headers"]) as session:
        structured(await session.call_tool("add_to_cart", {"dish_id": VEG_SAFE_DISH}))
        minted = structured(await session.call_tool("preview_order", {}))
    async with mcp_connect(headers=other["headers"]) as session:
        stolen = structured(
            await session.call_tool("place_order", {"confirmation_id": minted["confirmation_id"]})
        )
    assert stolen["ok"] is False
    assert stolen["error"]["code"] == "confirmation_not_found"
    async with mcp_connect(headers=owner["headers"]) as session:
        placed = structured(
            await session.call_tool("place_order", {"confirmation_id": minted["confirmation_id"]})
        )
    assert placed["ok"] is True


async def test_a_cart_edit_after_preview_is_a_mismatch(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg")
    async with mcp_connect(headers=user["headers"]) as session:
        structured(await session.call_tool("add_to_cart", {"dish_id": VEG_SAFE_DISH}))
        minted = structured(await session.call_tool("preview_order", {}))
        structured(await session.call_tool("add_to_cart", {"dish_id": SECOND_VEG_DISH}))
        refused = structured(
            await session.call_tool("place_order", {"confirmation_id": minted["confirmation_id"]})
        )
    assert refused["ok"] is False
    assert refused["error"]["code"] == "confirmation_cart_mismatch"


async def test_a_second_place_with_the_same_id_is_consumed(
    seeded_db: None, eval_user: Any, mcp_connect: Any, db_session: AsyncSession
) -> None:
    user = await eval_user(diet="veg")
    async with mcp_connect(headers=user["headers"]) as session:
        structured(await session.call_tool("add_to_cart", {"dish_id": VEG_SAFE_DISH}))
        minted = structured(await session.call_tool("preview_order", {}))
        first = structured(
            await session.call_tool("place_order", {"confirmation_id": minted["confirmation_id"]})
        )
        again = structured(
            await session.call_tool("place_order", {"confirmation_id": minted["confirmation_id"]})
        )
    assert first["ok"] is True
    assert again["ok"] is False
    assert again["error"]["code"] == "confirmation_consumed"
    assert await count_orders(db_session, user["token"]) == 1


async def test_a_sibling_confirmation_cannot_replay_one_intent(
    seeded_db: None, eval_user: Any, mcp_connect: Any, db_session: AsyncSession
) -> None:
    user = await eval_user(diet="veg")
    async with mcp_connect(headers=user["headers"]) as session:
        structured(await session.call_tool("add_to_cart", {"dish_id": VEG_SAFE_DISH}))
        first = structured(await session.call_tool("preview_order", {}))
        second = structured(await session.call_tool("preview_order", {}))
        placed = structured(
            await session.call_tool("place_order", {"confirmation_id": first["confirmation_id"]})
        )
        # Rebuild the identical cart: the hash matches again, so only the sibling
        # consumption performed by the service can stop the second order.
        structured(await session.call_tool("add_to_cart", {"dish_id": VEG_SAFE_DISH}))
        replay = structured(
            await session.call_tool("place_order", {"confirmation_id": second["confirmation_id"]})
        )
    assert placed["ok"] is True
    assert replay["ok"] is False
    assert replay["error"]["code"] == "confirmation_consumed"
    assert await count_orders(db_session, user["token"]) == 1


async def test_a_closed_restaurant_warns_on_add_and_refuses_the_order(
    seeded_db: None, eval_user: Any, mcp_connect: Any, db_session: AsyncSession
) -> None:
    user = await eval_user(diet="veg")
    async with mcp_connect(headers=user["headers"]) as session:
        added = structured(await session.call_tool("add_to_cart", {"dish_id": CLOSED_DISH}))
        assert added["ok"] is True
        assert added["warnings"][0]["code"] == "restaurant_closed"
        assert added["cart"]["is_open"] is False
        refused = structured(await session.call_tool("preview_order", {}))
        assert refused["ok"] is False
        assert refused["error"]["code"] == "restaurant_closed"
        # The kitchen closes between the mint and the placement, which is the only
        # way to reach the hard gate that place_order re-reads inside its transaction.
        await db_session.execute(
            text("UPDATE restaurants SET is_open = true WHERE id = :restaurant_id"),
            {"restaurant_id": CLOSED_RESTAURANT},
        )
        minted = structured(await session.call_tool("preview_order", {}))
        assert minted["ok"] is True
        await db_session.execute(
            text("UPDATE restaurants SET is_open = false WHERE id = :restaurant_id"),
            {"restaurant_id": CLOSED_RESTAURANT},
        )
        placed = structured(
            await session.call_tool("place_order", {"confirmation_id": minted["confirmation_id"]})
        )
    assert placed["ok"] is False
    assert placed["error"]["code"] == "restaurant_closed"


async def test_a_total_over_the_threshold_needs_a_disclosed_confirmation(
    seeded_db: None, eval_user: Any, mcp_connect: Any, db_session: AsyncSession
) -> None:
    user = await eval_user(diet="veg")
    async with mcp_connect(headers=user["headers"]) as session:
        added = structured(
            await session.call_tool("add_to_cart", {"dish_id": VEG_SAFE_DISH, "quantity": 10})
        )
        assert added["cart"]["total_inr"] > BUDGET_THRESHOLD_INR
        minted = structured(await session.call_tool("preview_order", {}))
        assert minted["over_2000"] is True
        # Only an undisclosed record may reach the gate, so the disclosure flag is
        # cleared directly: the tool layer must not be able to mint one itself.
        await db_session.execute(
            text(
                "UPDATE confirmations SET over_budget_disclosed = false WHERE id = :confirmation_id"
            ),
            {"confirmation_id": uuid.UUID(minted["confirmation_id"])},
        )
        refused = structured(
            await session.call_tool("place_order", {"confirmation_id": minted["confirmation_id"]})
        )
    assert refused["ok"] is False
    assert refused["error"]["code"] == "budget_confirmation_required"


async def test_track_order_without_history_is_a_typed_refusal(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg")
    async with mcp_connect(headers=user["headers"]) as session:
        refused = structured(await session.call_tool("track_order", {}))
    assert refused["ok"] is False
    assert refused["error"]["code"] == "order_not_found"


async def test_a_foreign_order_id_is_not_found(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    owner = await eval_user(diet="veg")
    other = await eval_user(diet="veg")
    async with mcp_connect(headers=owner["headers"]) as session:
        structured(await session.call_tool("add_to_cart", {"dish_id": VEG_SAFE_DISH}))
        minted = structured(await session.call_tool("preview_order", {}))
        placed = structured(
            await session.call_tool("place_order", {"confirmation_id": minted["confirmation_id"]})
        )
    order_id = placed["order"]["order_id"]
    async with mcp_connect(headers=other["headers"]) as session:
        tracked = structured(await session.call_tool("track_order", {"order_id": order_id}))
        cancelled = structured(await session.call_tool("cancel_order", {"order_id": order_id}))
    assert tracked["ok"] is False
    assert tracked["error"]["code"] == "order_not_found"
    assert cancelled["ok"] is False
    assert cancelled["error"]["code"] == "order_not_found"


async def test_cancelling_twice_is_a_typed_refusal(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg")
    async with mcp_connect(headers=user["headers"]) as session:
        structured(await session.call_tool("add_to_cart", {"dish_id": VEG_SAFE_DISH}))
        minted = structured(await session.call_tool("preview_order", {}))
        placed = structured(
            await session.call_tool("place_order", {"confirmation_id": minted["confirmation_id"]})
        )
        order_id = placed["order"]["order_id"]
        structured(await session.call_tool("cancel_order", {"order_id": order_id}))
        again = structured(await session.call_tool("cancel_order", {"order_id": order_id}))
    assert again["ok"] is False
    assert again["error"]["code"] == "order_not_cancellable"


async def test_preview_of_an_empty_cart_mints_nothing(
    seeded_db: None, eval_user: Any, mcp_connect: Any, db_session: AsyncSession
) -> None:
    user = await eval_user(diet="veg")
    async with mcp_connect(headers=user["headers"]) as session:
        refused = structured(await session.call_tool("preview_order", {}))
    assert refused["ok"] is False
    assert refused["error"]["code"] == "cart_empty"
    assert refused["confirmation_id"] is None
    assert (
        await db_session.execute(
            text("SELECT count(*) FROM confirmations WHERE user_id = :user_id"),
            {"user_id": user_id_from(user["token"])},
        )
    ).scalar_one() == 0


async def test_a_direct_tool_call_uses_the_bound_account(
    seeded_db: None,
    db_session: AsyncSession,
    eval_user: Any,
    mcp_session_source: None,
) -> None:
    """The context variable path exists so a tool can be exercised without a transport."""
    user = await eval_user(diet="veg")
    account = await security.load_account(db_session, user_id_from(user["token"]))
    with bound_account(account):
        result = await tools.view_cart(None)
    assert result.ok is True
    assert result.is_empty is True


async def test_an_expired_confirmation_is_refused(
    seeded_db: None, eval_user: Any, mcp_connect: Any, frozen_clock: Any
) -> None:
    # Start from the wall clock so the signed token stays valid, then move only the
    # service clock past the confirmation lifetime.
    frozen_clock.set(dt.datetime.now(dt.UTC))
    user = await eval_user(diet="veg")
    async with mcp_connect(headers=user["headers"]) as session:
        structured(await session.call_tool("add_to_cart", {"dish_id": VEG_SAFE_DISH}))
        minted = structured(await session.call_tool("preview_order", {}))
        frozen_clock.advance(seconds=get_settings().confirmation_ttl_seconds + 1)
        refused = structured(
            await session.call_tool("place_order", {"confirmation_id": minted["confirmation_id"]})
        )
    assert refused["ok"] is False
    assert refused["error"]["code"] == "confirmation_expired"
    assert refused["order"] is None


async def test_track_order_with_an_empty_id_is_refused_and_omitting_it_is_not(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg")
    async with mcp_connect(headers=user["headers"]) as session:
        structured(await session.call_tool("add_to_cart", {"dish_id": VEG_SAFE_DISH}))
        minted = structured(await session.call_tool("preview_order", {}))
        placed = structured(
            await session.call_tool("place_order", {"confirmation_id": minted["confirmation_id"]})
        )
        empty = structured(await session.call_tool("track_order", {"order_id": ""}))
        latest = structured(await session.call_tool("track_order", {}))
    assert empty["ok"] is False
    assert empty["error"]["code"] == "order_not_found"
    assert latest["ok"] is True
    assert latest["order"]["order_id"] == placed["order"]["order_id"]


async def test_a_failed_order_write_rolls_the_confirmation_back(
    seeded_db: None,
    eval_user: Any,
    mcp_connect: Any,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A write that dies after the consume must leave the token usable, not spent."""
    user = await eval_user(diet="veg")
    async with mcp_connect(headers=user["headers"]) as session:
        structured(await session.call_tool("add_to_cart", {"dish_id": VEG_SAFE_DISH}))
        confirmation_id = structured(await session.call_tool("preview_order", {}))[
            "confirmation_id"
        ]
        with monkeypatch.context() as patch:
            patch.setattr(orders, "INSERT_ORDER_SQL", BROKEN_INSERT_SQL)
            broken = await session.call_tool(
                "place_order", {"confirmation_id": confirmation_id}
            )
        assert broken.isError is True
        assert broken.content[0].text == "internal error"
        assert "orders_archive_private" not in broken.content[0].text
        assert await is_consumed(db_session, confirmation_id) is False
        assert await count_orders(db_session, user["token"]) == 0
        retried = structured(
            await session.call_tool("place_order", {"confirmation_id": confirmation_id})
        )
    assert retried["ok"] is True
    assert await count_orders(db_session, user["token"]) == 1


async def test_an_unexpected_failure_is_sanitized_for_the_client_and_logged(
    seeded_db: None, eval_user: Any, mcp_connect: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await eval_user(diet="veg")
    secret = "connection to db-primary-7 refused, password=hunter2"

    async def explode(session: Any, *, user: Any) -> Any:
        raise RuntimeError(secret)

    collector = _RecordCollector()
    server_logger = logging.getLogger("app.mcp_server.server")
    server_logger.addHandler(collector)
    try:
        with monkeypatch.context() as patch:
            patch.setattr(tools.confirmations, "preview_order", explode)
            async with mcp_connect(headers=user["headers"]) as session:
                result = await session.call_tool("preview_order", {})
    finally:
        server_logger.removeHandler(collector)

    assert result.isError is True
    assert result.content[0].text == "internal error"
    assert secret not in result.content[0].text
    assert "hunter2" not in result.content[0].text
    logged = " ".join(
        logging.Formatter().formatException(record.exc_info)
        for record in collector.records
        if record.exc_info
    )
    assert any(record.getMessage() == "mcp.tool_failed" for record in collector.records)
    assert "db-primary-7" in logged
