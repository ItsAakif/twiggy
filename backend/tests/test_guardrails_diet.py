"""Diet guardrail tests: the frozen 24 case matrix, the SQL twin, and refusals.

Why: diet is enforced twice (search filter in SQL, add and place in Python), so a
table of all 24 combinations is asserted against an independently written
expectation, and the SQL predicate is compared with the same table.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce import carts
from app.commerce.schemas import UserContext
from app.core.enums import normalize_diet
from app.core.errors import AppError
from app.guardrails.diet import diet_allows, diet_scope, matrix_rows, scope_sql

DIETS = ("veg", "jain", "eggetarian", "nonveg")
VEG_TYPES = ("veg", "egg", "nonveg")

# Written from the rule, not from the implementation: veg needs veg; jain needs veg
# and jain_friendly; eggetarian adds egg; nonveg adds everything.
EXPECTED: dict[tuple[str, str, bool], bool] = {
    ("veg", "veg", False): True,
    ("veg", "veg", True): True,
    ("veg", "egg", False): False,
    ("veg", "egg", True): False,
    ("veg", "nonveg", False): False,
    ("veg", "nonveg", True): False,
    ("jain", "veg", False): False,
    ("jain", "veg", True): True,
    ("jain", "egg", False): False,
    ("jain", "egg", True): False,
    ("jain", "nonveg", False): False,
    ("jain", "nonveg", True): False,
    ("eggetarian", "veg", False): True,
    ("eggetarian", "veg", True): True,
    ("eggetarian", "egg", False): True,
    ("eggetarian", "egg", True): True,
    ("eggetarian", "nonveg", False): False,
    ("eggetarian", "nonveg", True): False,
    ("nonveg", "veg", False): True,
    ("nonveg", "veg", True): True,
    ("nonveg", "egg", False): True,
    ("nonveg", "egg", True): True,
    ("nonveg", "nonveg", False): True,
    ("nonveg", "nonveg", True): True,
}
BENGALURU = (12.9716, 77.5946)


def context_for(user_id: Any, *, diet: str) -> UserContext:
    return UserContext(
        user_id=user_id, diet=diet, allergens=(), lat=BENGALURU[0], lng=BENGALURU[1]
    )


def test_the_matrix_has_all_twenty_four_cases() -> None:
    rows = matrix_rows()
    assert len(rows) == 24
    assert len(EXPECTED) == 24


@pytest.mark.parametrize(("diet", "veg_type", "jain_friendly"), sorted(EXPECTED))
def test_diet_matrix_matches_the_frozen_rule(
    diet: str, veg_type: str, jain_friendly: bool
) -> None:
    assert diet_allows(diet, veg_type, jain_friendly) is EXPECTED[(diet, veg_type, jain_friendly)]


def test_dataset_egg_maps_to_the_eggetarian_diet() -> None:
    assert normalize_diet("egg") == "eggetarian"
    assert normalize_diet("non-veg") == "nonveg"
    assert normalize_diet("vegetarian") == "veg"
    assert diet_allows("eggetarian", "egg", False) is True
    assert diet_allows("veg", "egg", False) is False


def test_unknown_diet_is_rejected_instead_of_guessed() -> None:
    with pytest.raises(ValueError):
        diet_scope("pescatarian")


async def test_sql_fragment_agrees_with_the_python_matrix(
    seeded_db: None, db_session: AsyncSession
) -> None:
    """Synthetic rows, so the comparison cannot depend on the seeded catalogue."""
    synthetic = [
        ("veg", True),
        ("veg", False),
        ("egg", True),
        ("egg", False),
        ("nonveg", True),
        ("nonveg", False),
    ]
    values = ", ".join(
        f"(CAST('{veg_type}' AS text), CAST('{str(jain).lower()}' AS boolean))"
        for veg_type, jain in synthetic
    )
    for diet in DIETS:
        clause, params = scope_sql(diet_scope(diet), veg_type_column="veg_type")
        rows = (
            await db_session.execute(
                text(
                    "SELECT veg_type, jain_friendly FROM (VALUES " + values + ") "
                    "AS t(veg_type, jain_friendly) WHERE " + clause
                ),
                params,
            )
        ).all()
        sql_allowed = {(row.veg_type, row.jain_friendly) for row in rows}
        python_allowed = {
            (veg_type, jain)
            for veg_type, jain in synthetic
            if diet_allows(diet, veg_type, jain)
        }
        assert sql_allowed == python_allowed, diet


async def test_add_to_cart_rejects_a_nonveg_dish_for_a_veg_profile(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user({"diet": "veg"}), diet="veg")
    with pytest.raises(AppError) as raised:
        await carts.add_item(db_session, user=user, dish_id="D0002")
    assert raised.value.code == "diet_violation"
    assert raised.value.http_status == 422
    assert raised.value.details["dish_id"] == "D0002"
    assert raised.value.details["diet"] == "veg"
    view = await carts.get_cart(db_session, user=user)
    assert view.is_empty is True


async def test_add_to_cart_rejects_a_non_jain_dish_for_a_jain_profile(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user({"diet": "jain"}), diet="jain")
    with pytest.raises(AppError) as raised:
        await carts.add_item(db_session, user=user, dish_id="D0001")
    assert raised.value.code == "diet_violation"
    assert raised.value.details["jain_friendly"] is False


async def test_add_to_cart_rejects_an_egg_dish_for_a_veg_profile(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user({"diet": "veg"}), diet="veg")
    with pytest.raises(AppError) as raised:
        await carts.add_item(db_session, user=user, dish_id="D0056")
    assert raised.value.code == "diet_violation"
    assert raised.value.details["veg_type"] == "egg"


async def test_eggetarian_can_add_the_egg_dish(
    seeded_db: None,
    db_session: AsyncSession,
    make_user: Callable[..., Awaitable[Any]],
) -> None:
    user = context_for(await make_user({"diet": "eggetarian"}), diet="eggetarian")
    view = await carts.add_item(db_session, user=user, dish_id="D0056")
    assert [line.dish_id for line in view.items] == ["D0056"]
