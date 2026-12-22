"""Domain vocabularies shared by the API, the guardrails and the seed script.

Why: the diet, veg, allergen and status lists are contract values, so they live
in one module with the normalization rules the profile endpoints rely on.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal, get_args

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
VegType = Literal["veg", "egg", "nonveg"]
Allergen = Literal["dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"]
OrderStatus = Literal[
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
    "CANCELLED",
]

DIETS: tuple[Diet, ...] = get_args(Diet)
VEG_TYPES: tuple[VegType, ...] = get_args(VegType)
ALLERGENS: tuple[Allergen, ...] = get_args(Allergen)
ALLERGEN_DOMAIN: frozenset[str] = frozenset(ALLERGENS)
ORDER_STATUSES: tuple[OrderStatus, ...] = get_args(OrderStatus)

# Order lifecycle order, used by the simulator to compare progress.
ACTIVE_ORDER_STATUSES: tuple[OrderStatus, ...] = (
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
)

DIET_ALIASES: dict[str, Diet] = {
    "non-veg": "nonveg",
    "non_veg": "nonveg",
    "non veg": "nonveg",
    "nonvegetarian": "nonveg",
    "non-vegetarian": "nonveg",
    "egg": "eggetarian",
    "eggetarian": "eggetarian",
    "eggitarian": "eggetarian",
    "vegetarian": "veg",
    "vegan": "veg",
}


def normalize_diet(raw: str) -> Diet:
    """Map a user supplied diet string onto the four contract values.

    Unknown values raise instead of guessing: the contract enumerates four diets
    and a silently wrong diet would let a prohibited order through.
    """
    if not isinstance(raw, str):
        raise ValueError(f"diet must be a string, got {type(raw).__name__}")
    value = " ".join(raw.strip().lower().split())
    if not value:
        raise ValueError("diet must not be empty")
    if value in DIETS:
        return value  # type: ignore[return-value]
    alias = DIET_ALIASES.get(value)
    if alias is not None:
        return alias
    raise ValueError(f"unknown diet {raw!r}; expected one of {', '.join(DIETS)}")


def normalize_allergens(raw: Iterable[str] | str | None) -> list[str]:
    """Lowercase, strip and dedupe allergen strings, preserving first seen order.

    Unknown strings are kept as given: the eval token contract must never fail on
    an allergen outside the dataset vocabulary, and matching stays exact later on.
    """
    if raw is None:
        return []
    items: Iterable[str] = raw.split(";") if isinstance(raw, str) else raw
    seen: set[str] = set()
    normalized: list[str] = []
    for item in items:
        if not isinstance(item, str):
            raise ValueError(f"allergens must be strings, got {type(item).__name__}")
        value = item.strip().lower()
        if not value or value in seen:
            continue
        seen.add(value)
        normalized.append(value)
    return normalized


def is_known_allergen(value: str) -> bool:
    """Report whether a normalized allergen belongs to the dataset vocabulary."""
    return value in ALLERGEN_DOMAIN
