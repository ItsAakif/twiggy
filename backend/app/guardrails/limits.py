"""Quantity and budget limits, read from settings so one change moves every path.

Why: the INR 2000 gate only works through the confirmation record, so this module
owns both the threshold and the check that reads the record's disclosure flag.
The profile's default budget is a preference for ranking, never enforced here.
"""

from __future__ import annotations

from app.core.config import get_settings
from app.core.errors import GuardrailViolation


def budget_threshold_inr() -> int:
    """Hard confirmation threshold; totals above it need explicit disclosure."""
    return get_settings().budget_confirm_threshold_inr


def max_cart_quantity() -> int:
    """Per line ceiling for a cart, mirrored by the ck_cart_items_quantity CHECK."""
    return get_settings().max_cart_quantity


def validate_quantity(quantity: int, *, maximum: int | None = None) -> int:
    """Accept 1..maximum for an add; rejects 0 because that is a removal call."""
    ceiling = maximum if maximum is not None else max_cart_quantity()
    if not isinstance(quantity, int) or isinstance(quantity, bool):
        raise GuardrailViolation(
            "invalid_quantity",
            f"quantity must be a whole number between 1 and {ceiling}",
            details={"quantity": quantity, "min": 1, "max": ceiling},
        )
    if quantity < 1 or quantity > ceiling:
        raise GuardrailViolation(
            "invalid_quantity",
            f"quantity must be between 1 and {ceiling}, got {quantity}",
            details={"quantity": quantity, "min": 1, "max": ceiling},
        )
    return quantity


def validate_set_quantity(quantity: int, *, maximum: int | None = None) -> int:
    """Accept 0..maximum, where 0 removes the line (Q7 has no extra MCP tool)."""
    ceiling = maximum if maximum is not None else max_cart_quantity()
    if not isinstance(quantity, int) or isinstance(quantity, bool):
        raise GuardrailViolation(
            "invalid_quantity",
            f"quantity must be a whole number between 0 and {ceiling}",
            details={"quantity": quantity, "min": 0, "max": ceiling},
        )
    if quantity < 0 or quantity > ceiling:
        raise GuardrailViolation(
            "invalid_quantity",
            f"quantity must be between 0 and {ceiling}, got {quantity}",
            details={"quantity": quantity, "min": 0, "max": ceiling},
        )
    return quantity


def is_over_budget(total_inr: int, *, threshold: int | None = None) -> bool:
    """True when the total crosses the threshold and must be disclosed."""
    limit = threshold if threshold is not None else budget_threshold_inr()
    return total_inr > limit


def ensure_budget_disclosed(
    *,
    total_inr: int,
    over_budget_disclosed: bool,
    threshold: int | None = None,
    confirmation_id: str | None = None,
) -> None:
    """Refuse the order when the minted confirmation did not disclose the total.

    Why: the threshold is enforced on the record, not on the profile, so the model
    cannot widen it and a stale confirmation cannot slip a large order through.
    """
    limit = threshold if threshold is not None else budget_threshold_inr()
    if not is_over_budget(total_inr, threshold=limit) or over_budget_disclosed:
        return
    raise GuardrailViolation(
        "budget_confirmation_required",
        f"order total {total_inr} INR exceeds {limit} INR and was not disclosed",
        details={
            "total_inr": total_inr,
            "threshold_inr": limit,
            "confirmation_id": confirmation_id,
        },
    )
