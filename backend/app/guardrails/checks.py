"""One entry point that runs every per dish guardrail in a fixed order.

Why: add_to_cart, preview_order and place_order must refuse exactly the same
dishes, so they all call these functions with rows read from the database in the
current transaction. Allergen is checked before diet because it is the safety
rule that must never be reported second.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from app.guardrails.allergens import ensure_no_allergen_conflict
from app.guardrails.availability import restaurant_warnings
from app.guardrails.diet import ensure_diet_allows


@dataclass(frozen=True, slots=True)
class GuardrailDish:
    """The only dish fields a guardrail may read; no description, ever."""

    dish_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    allergens: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class GuardrailProfile:
    """Caller constraints needed by the checks; user_id is deliberately absent."""

    diet: str
    allergens: tuple[str, ...] = ()


def _field(source: Any, *names: str) -> Any:
    if isinstance(source, Mapping):
        for name in names:
            if name in source:
                return source[name]
        return None
    for name in names:
        if hasattr(source, name):
            return getattr(source, name)
    return None


def guardrail_dish(source: Any) -> GuardrailDish:
    """Normalize an ORM row, a row mapping or a plain dict into GuardrailDish."""
    allergens = _field(source, "allergens") or ()
    return GuardrailDish(
        dish_id=str(_field(source, "dish_id", "id")),
        name=str(_field(source, "name", "dish_name") or ""),
        veg_type=str(_field(source, "veg_type") or ""),
        jain_friendly=bool(_field(source, "jain_friendly")),
        allergens=tuple(str(allergen) for allergen in allergens),
    )


def check_dish(dish: GuardrailDish, profile: GuardrailProfile) -> None:
    """Raise the first violating guardrail for one dish, in a documented order."""
    ensure_no_allergen_conflict(
        dish_allergens=dish.allergens,
        profile_allergens=profile.allergens,
        dish_id=dish.dish_id,
        dish_name=dish.name,
    )
    ensure_diet_allows(
        diet=profile.diet,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        dish_id=dish.dish_id,
        dish_name=dish.name,
    )


def check_cart(dishes: Iterable[GuardrailDish], profile: GuardrailProfile) -> None:
    """Re-run every per dish guardrail over a whole cart; used on the write path."""
    for dish in dishes:
        check_dish(dish, profile)


def cart_warnings(
    *,
    restaurant_is_open: bool,
    restaurant_id: str | None = None,
    restaurant_name: str | None = None,
) -> list[dict[str, Any]]:
    """Non blocking warnings for a cart view (a closed restaurant is a warning here)."""
    return restaurant_warnings(
        restaurant_is_open,
        restaurant_id=restaurant_id,
        restaurant_name=restaurant_name,
    )
