"""Deterministic guardrails, the only place a hard constraint may be enforced.

Why: the model is never trusted with allergen, diet, budget or availability
rules, so every refusal is a function here that the write path must call.
This package imports only app.core, never app.commerce, which keeps the
dependency direction (router -> commerce -> guardrails -> core) enforceable.
"""

from __future__ import annotations

from app.guardrails.allergens import (
    allergen_intersection,
    ensure_no_allergen_conflict,
    exclusion_sql,
    has_allergen_conflict,
)
from app.guardrails.availability import (
    closure_warning,
    ensure_restaurant_open,
    is_within_open_hours,
    restaurant_orderable,
    restaurant_warnings,
)
from app.guardrails.checks import (
    GuardrailDish,
    GuardrailProfile,
    cart_warnings,
    check_cart,
    check_dish,
    guardrail_dish,
)
from app.guardrails.diet import (
    DietScope,
    combine_scopes,
    diet_allows,
    diet_scope,
    ensure_diet_allows,
    scope_sql,
    veg_only_scope,
)
from app.guardrails.limits import (
    budget_threshold_inr,
    ensure_budget_disclosed,
    is_over_budget,
    max_cart_quantity,
    validate_quantity,
    validate_set_quantity,
)

__all__ = [
    "DietScope",
    "GuardrailDish",
    "GuardrailProfile",
    "allergen_intersection",
    "budget_threshold_inr",
    "cart_warnings",
    "check_cart",
    "check_dish",
    "closure_warning",
    "combine_scopes",
    "diet_allows",
    "diet_scope",
    "ensure_budget_disclosed",
    "ensure_diet_allows",
    "ensure_no_allergen_conflict",
    "ensure_restaurant_open",
    "exclusion_sql",
    "guardrail_dish",
    "has_allergen_conflict",
    "is_over_budget",
    "is_within_open_hours",
    "max_cart_quantity",
    "restaurant_orderable",
    "restaurant_warnings",
    "scope_sql",
    "validate_quantity",
    "validate_set_quantity",
    "veg_only_scope",
]
