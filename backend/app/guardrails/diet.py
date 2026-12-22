"""The diet matrix, shared by the write path and the search filter.

Why: a dish hidden by search and a dish refused at add time must follow exactly
one rule, so the matrix is declared once here and rendered into SQL from the same
tables. The dataset veg_type "egg" is the dish side of the contract diet
"eggetarian"; profile strings are normalized by app.core.enums.normalize_diet.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from app.core.enums import DIETS, VEG_TYPES, normalize_diet
from app.core.errors import GuardrailViolation

# Frozen matrix (architecture plan section 3.6): allowed veg types per diet.
DIET_VEG_TYPES: dict[str, frozenset[str]] = {
    "veg": frozenset({"veg"}),
    "jain": frozenset({"veg"}),
    "eggetarian": frozenset({"veg", "egg"}),
    "nonveg": frozenset({"veg", "egg", "nonveg"}),
}

# Diets that additionally require the dish to be Jain friendly.
JAIN_DIETS: frozenset[str] = frozenset({"jain"})

ALL_ALLOWED_VEG_TYPES: frozenset[str] = frozenset(VEG_TYPES)


@dataclass(frozen=True, slots=True)
class DietScope:
    """A resolved diet filter: which veg types pass, and whether Jain applies.

    Why a value object: search combines the caller's profile diet with explicit
    filters, and the combined result must be expressible as one SQL predicate.
    """

    veg_types: frozenset[str]
    require_jain_friendly: bool = False

    def allows(self, veg_type: str, jain_friendly: bool) -> bool:
        if veg_type not in self.veg_types:
            return False
        return bool(jain_friendly) or not self.require_jain_friendly


def diet_scope(diet: str) -> DietScope:
    """Resolve a contract diet string into its scope, raising on unknown diets."""
    normalized = normalize_diet(diet)
    return DietScope(DIET_VEG_TYPES[normalized], normalized in JAIN_DIETS)


def veg_only_scope() -> DietScope:
    """Scope used by the explicit veg=true filter, which narrows any diet."""
    return DietScope(frozenset({"veg"}))


def diet_allows(diet: str, veg_type: str, jain_friendly: bool) -> bool:
    """Pure matrix lookup; the frozen 24 case table is asserted in tests."""
    return diet_scope(diet).allows(veg_type, jain_friendly)


def combine_scopes(*scopes: DietScope | None) -> DietScope:
    """Intersect scopes so an explicit filter can only narrow the profile.

    Why: a caller whose profile is Jain must not be able to widen the rules by
    asking for diet=nonveg, so the intersection of every requested scope wins.
    """
    active: Sequence[DietScope] = [scope for scope in scopes if scope is not None]
    if not active:
        return DietScope(ALL_ALLOWED_VEG_TYPES)
    veg_types = active[0].veg_types
    for scope in active[1:]:
        veg_types = veg_types & scope.veg_types
    if not veg_types:
        raise ValueError("combined diet scopes allow no veg type")
    return DietScope(veg_types, any(scope.require_jain_friendly for scope in active))


def scope_sql(
    scope: DietScope,
    *,
    veg_type_column: str = "veg_type",
    jain_column: str = "jain_friendly",
    param: str = "diet_veg_types",
) -> tuple[str, dict[str, list[str]]]:
    """Render the scope as a SQL predicate with its bind parameters.

    Why: search filters and the guardrail then share one source of truth, so the
    two cannot drift (a test compares this predicate against diet_allows).
    """
    clauses = [f"{veg_type_column} = ANY(CAST(:{param} AS text[]))"]
    if scope.require_jain_friendly:
        clauses.append(f"{jain_column} = true")
    return " AND ".join(clauses), {param: sorted(scope.veg_types)}


def ensure_diet_allows(
    *,
    diet: str,
    veg_type: str,
    jain_friendly: bool,
    dish_id: str | None = None,
    dish_name: str | None = None,
) -> None:
    """Refuse a dish that breaks the caller's diet; never returns a boolean."""
    if diet_allows(diet, veg_type, jain_friendly):
        return
    normalized = normalize_diet(diet)
    jain_note = ", and a Jain order must also be Jain friendly" if normalized in JAIN_DIETS else ""
    dish_label = f"dish {dish_id}" if dish_id else "this dish"
    raise GuardrailViolation(
        "diet_violation",
        f"{dish_label} is {veg_type}, which a {normalized} diet does not allow{jain_note}",
        details={
            "dish_id": dish_id,
            "dish_name": dish_name,
            "diet": normalized,
            "veg_type": veg_type,
            "jain_friendly": jain_friendly,
        },
    )


def matrix_rows() -> list[dict[str, Any]]:
    """Flatten the matrix into rows, used by tests and diagnostics."""
    return [
        {
            "diet": diet,
            "veg_type": veg_type,
            "jain_friendly": jain_friendly,
            "allowed": diet_allows(diet, veg_type, jain_friendly),
        }
        for diet in DIETS
        for veg_type in VEG_TYPES
        for jain_friendly in (False, True)
    ]
