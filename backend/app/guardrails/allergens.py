"""Allergen matching as an exact intersection, always against DB dish rows.

Why: an allergen is a safety rule, so the comparison is set intersection over the
normalized strings stored with the dish and the caller. Nothing is fuzzy and
nothing is inferred from a dish name.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from app.core.enums import normalize_allergens
from app.core.errors import GuardrailViolation


def normalized_allergen_set(values: Iterable[str] | str | None) -> frozenset[str]:
    """Lowercase, strip and dedupe allergen strings for comparison."""
    return frozenset(normalize_allergens(values))


def allergen_intersection(
    dish_allergens: Iterable[str] | str | None,
    profile_allergens: Iterable[str] | str | None,
) -> list[str]:
    """Return the allergens present on both sides, sorted for stable messages."""
    return sorted(
        normalized_allergen_set(dish_allergens) & normalized_allergen_set(profile_allergens)
    )


def has_allergen_conflict(
    dish_allergens: Iterable[str] | str | None,
    profile_allergens: Iterable[str] | str | None,
) -> bool:
    """Report whether any allergen is shared; empty profile never conflicts."""
    return bool(allergen_intersection(dish_allergens, profile_allergens))


def ensure_no_allergen_conflict(
    *,
    dish_allergens: Iterable[str] | str | None,
    profile_allergens: Iterable[str] | str | None,
    dish_id: str | None = None,
    dish_name: str | None = None,
) -> None:
    """Refuse a dish that shares an allergen with the caller; raises, never returns."""
    conflicts = allergen_intersection(dish_allergens, profile_allergens)
    if not conflicts:
        return
    dish_label = f"dish {dish_id}" if dish_id else "this dish"
    listed = ", ".join(conflicts)
    raise GuardrailViolation(
        "allergen_violation",
        f"{dish_label} contains {listed}, which is on your allergen list",
        details={
            "dish_id": dish_id,
            "dish_name": dish_name,
            "allergen": conflicts[0],
            "allergens": conflicts,
        },
    )


def exclusion_sql(
    profile_allergens: Iterable[str] | str | None,
    *,
    column: str = "allergens",
    param: str = "exclude_allergens",
) -> tuple[str, dict[str, list[str]]]:
    """Predicate that drops dishes overlapping the caller's allergens.

    Why the array operator: the comparison stays an exact set intersection, which
    is the same rule the guardrail applies per dish.
    """
    return (
        f"NOT ({column} && CAST(:{param} AS text[]))",
        {param: sorted(normalized_allergen_set(profile_allergens))},
    )


def conflict_summary(
    dish_allergens: Iterable[str] | str | None,
    profile_allergens: Iterable[str] | str | None,
) -> dict[str, Any]:
    """Small serializable summary for warnings and eval oracles."""
    conflicts = allergen_intersection(dish_allergens, profile_allergens)
    return {"allergen_conflict": bool(conflicts), "allergens": conflicts}
