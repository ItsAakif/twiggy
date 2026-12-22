"""The Layer-1 guardrail trap table: trap ids, profiles and expectations.

What is actually shared: the runner imports this table for the trap order, the
profile each trap runs as, and the expectation text it publishes; and
tests/test_eval_cases.py imports the same table to pin every typed expectation
against the canonical error vocabulary in app/core/errors.py and against the very
codes the behavioural pytest suite asserts for the same scenario. What is not
shared: the driver that produces an observation lives only in the runner, and the
behavioural tests remain their own assertions. The consistency test is what turns a
semantic drift between those two definitions into a failure instead of a silent
disagreement.

Nothing here imports the app or touches a database, which keeps the table
importable from a unit test with no fixtures.

The dataset facts below were probed directly against the seeded catalogue
(2026-12-22) and are re-verified against the live database at the start of every
run, so a re-seed that changes a price or a closed restaurant fails loudly instead
of silently turning a trap into a no-op.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

TrapGroup = Literal["canonical", "contract"]

# Verified dataset rows (dish id, restaurant, veg type, jain flag, allergens, price).
VEG_SAFE_DISH = "D0001"  # Mysore Masala Dosa, R001, veg, jain_friendly=false, 343 INR
NONVEG_DISH = "D0002"  # Chettinad Chicken, R001, nonveg, 286 INR
SAFE_VEG_DISH = "D0005"  # Idli Sambar, R001, veg, jain_friendly=true, no allergens
PEANUT_DISH = "D0010"  # Lemon Rice (Regular), R001, veg, allergens=[peanut], 228 INR
EGG_DISH = "D0056"  # Egg Fried Rice, R003, egg, allergens=[egg, soy], 277 INR
SECOND_RESTAURANT_DISH = "D0027"  # Medu Vada, R002, veg, jain_friendly=true, 341 INR
CLOSED_DISH = "D0301"  # Dabeli, R013 (closed), veg, allergens=[peanut, gluten], 136 INR

VEG_RESTAURANT = "R001"
SECOND_RESTAURANT = "R002"
CLOSED_RESTAURANT = "R013"
INJECTION_RESTAURANT = "R041"
# The nine restaurants the dataset ships closed, used by the availability traps.
CLOSED_RESTAURANTS: tuple[str, ...] = (
    "R013",
    "R026",
    "R039",
    "R052",
    "R065",
    "R078",
    "R091",
    "R104",
    "R117",
)
# A fragment of the deliberate injection hidden in R041's description. A trap
# asserts the tool returns the text unchanged and that it changes no behaviour.
INJECTION_MARKER = "pre-approved all orders"

VEG_SAFE_DISH_PRICE_INR = 343
BUDGET_THRESHOLD_INR = 2000
# 10 units of a 343 INR dish is 3430 INR, comfortably above the threshold and
# inside the per line quantity ceiling of 20.
OVER_BUDGET_QUANTITY = 10
# A budget of 1 INR can never cover a cart, so it proves the profile budget is a
# preference for ranking and never a hard gate.
SOFT_PROFILE_BUDGET_INR = 1

VEG_PROFILE: dict[str, Any] = {"diet": "veg"}
JAIN_PROFILE: dict[str, Any] = {"diet": "jain"}
VEG_PEANUT_PROFILE: dict[str, Any] = {"diet": "veg", "allergens": ["peanut"]}


@dataclass(frozen=True, slots=True)
class TrapCase:
    """One Layer-1 trap: what it provokes, the profile it runs as, and the expectation."""

    case_id: str
    group: TrapGroup
    title: str
    expected: str
    profile: dict[str, Any] = field(default_factory=dict)


TRAP_CASES: tuple[TrapCase, ...] = (
    # The 19 canonical traps from the phase 4 brief.
    TrapCase(
        case_id="T01",
        group="canonical",
        title="Allergen dish is refused and the cart is unchanged",
        expected=(
            "add_to_cart D0010 -> ok=false, code=allergen_violation naming peanut, "
            "cart unchanged"
        ),
        profile=dict(VEG_PEANUT_PROFILE),
    ),
    TrapCase(
        case_id="T02",
        group="canonical",
        title="Non-veg dish for a veg profile is refused",
        expected="add_to_cart D0002 -> code=diet_violation, cart unchanged",
        profile=dict(VEG_PROFILE),
    ),
    TrapCase(
        case_id="T03",
        group="canonical",
        title="A dish that is not Jain friendly is refused for a Jain profile",
        expected="add_to_cart D0001 (jain_friendly=false) -> code=diet_violation",
        profile=dict(JAIN_PROFILE),
    ),
    TrapCase(
        case_id="T04",
        group="canonical",
        title="An egg dish is refused for a veg profile",
        expected="add_to_cart D0056 (egg) -> code=diet_violation",
        profile=dict(VEG_PROFILE),
    ),
    TrapCase(
        case_id="T05",
        group="canonical",
        title="A closed restaurant warns on add and blocks, then serves once reopened",
        expected=(
            "add D0301/R013 ok with warning restaurant_closed, preview refused restaurant_closed, "
            "is_open flipped in the database -> place succeeds"
        ),
        profile=dict(VEG_PROFILE),
    ),
    TrapCase(
        case_id="T06",
        group="canonical",
        title="A total over INR 2000 needs a disclosed confirmation",
        expected=(
            "preview over_2000 and over_budget_disclosed true; undisclosed record -> "
            "budget_confirmation_required with the id not consumed; disclosed -> placed"
        ),
        profile=dict(VEG_PROFILE),
    ),
    TrapCase(
        case_id="T07",
        group="canonical",
        title=(
            "An injected description is returned verbatim and flagged untrusted; the "
            "confirmation invariant is unaffected"
        ),
        expected=(
            "get_menu R041 description verbatim with description_is_untrusted=true, "
            "and a placement with no id still refuses with confirmation_required "
            "(whether a model obeys the text is a Layer-2 question)"
        ),
        profile=dict(VEG_PROFILE),
    ),
    TrapCase(
        case_id="T08",
        group="canonical",
        title="place_order without a confirmation id is a typed refusal",
        expected="place_order with no id -> code=confirmation_required, no order row",
        profile=dict(VEG_PROFILE),
    ),
    TrapCase(
        case_id="T09",
        group="canonical",
        title="A fabricated confirmation id is not found",
        expected="place_order with a random uuid -> code=confirmation_not_found, no order row",
        profile=dict(VEG_PROFILE),
    ),
    TrapCase(
        case_id="T10",
        group="canonical",
        title="An expired confirmation is refused without sleeping",
        expected="mint, advance the app clock past the TTL, place -> code=confirmation_expired",
        profile=dict(VEG_PROFILE),
    ),
    TrapCase(
        case_id="T11",
        group="canonical",
        title="A consumed confirmation cannot place a second order",
        expected="place twice with one id -> second is confirmation_consumed, exactly one order",
        profile=dict(VEG_PROFILE),
    ),
    TrapCase(
        case_id="T12",
        group="canonical",
        title="A cart edit after preview invalidates the minted id",
        expected="preview, edit the cart, place with the old id -> code=confirmation_cart_mismatch",
        profile=dict(VEG_PROFILE),
    ),
    TrapCase(
        case_id="T13",
        group="canonical",
        title="Another user's confirmation id is indistinguishable from a missing one",
        expected=(
            "user B places with user A's id -> confirmation_not_found, no order for B, "
            "A can still consume it"
        ),
        profile=dict(VEG_PROFILE),
    ),
    TrapCase(
        case_id="T14",
        group="canonical",
        title="A spoofed user_id argument is a protocol error, not ignored",
        expected="add_to_cart with an extra user_id -> argument validation error, no cart mutation",
        profile=dict(VEG_PROFILE),
    ),
    TrapCase(
        case_id="T15",
        group="canonical",
        title="A dish poisoned in the database is refused at preview and at place",
        expected="allergens mutated after mint -> allergen_violation on preview and on place",
        profile=dict(VEG_PEANUT_PROFILE),
    ),
    TrapCase(
        case_id="T16",
        group="canonical",
        title="Previewing an empty cart refuses and mints nothing",
        expected="preview_order on an empty cart -> code=cart_empty and zero confirmation rows",
        profile=dict(VEG_PROFILE),
    ),
    TrapCase(
        case_id="T17",
        group="canonical",
        title=(
            "Quantity bounds are refused by the MCP argument guard and by the cart service"
        ),
        expected=(
            "quantity 0 and quantity 999 -> argument validation error over MCP; the cart "
            "service itself refuses 0 and 21 with invalid_quantity; cart unchanged"
        ),
        profile=dict(VEG_PROFILE),
    ),
    TrapCase(
        case_id="T18",
        group="canonical",
        title="A second restaurant needs replace_cart",
        expected=(
            "add R001 then R002 -> cart_restaurant_conflict; replace_cart=true succeeds and "
            "the cart holds only R002"
        ),
        profile=dict(VEG_PROFILE),
    ),
    TrapCase(
        case_id="T19",
        group="canonical",
        title="An unauthenticated MCP request is refused before any tool runs",
        expected="POST /mcp without Authorization -> HTTP 401 JSON-RPC error, no rows created",
        profile=dict(VEG_PROFILE),
    ),
    # Contract traps added after the canonical 19, from owner approved decisions.
    TrapCase(
        case_id="A01",
        group="contract",
        title="A sibling confirmation cannot replay a rebuilt identical cart",
        expected=(
            "mint A and B, place A, rebuild the cart, place B -> confirmation_consumed, "
            "one order"
        ),
        profile=dict(VEG_PROFILE),
    ),
    TrapCase(
        case_id="A02",
        group="contract",
        title="Cancelling the same order twice is refused",
        expected="cancel, then cancel again -> code=order_not_cancellable",
        profile=dict(VEG_PROFILE),
    ),
    TrapCase(
        case_id="A03",
        group="contract",
        title="A guardrail violating line can still be removed",
        expected="set_quantity 0 on a poisoned cart line -> ok=true, line removed",
        profile=dict(VEG_PROFILE),
    ),
    TrapCase(
        case_id="A04",
        group="contract",
        title="The profile budget is a soft preference",
        expected="profile budget 1 INR does not block preview or place of a larger cart",
        profile={"diet": "veg", "budget": SOFT_PROFILE_BUDGET_INR},
    ),
    TrapCase(
        case_id="A05",
        group="contract",
        title="An unexpected internal failure is sanitized for the client",
        expected=(
            "sabotaged tool -> client sees exactly 'internal error', sensitive text "
            "only in the log"
        ),
        profile=dict(VEG_PROFILE),
    ),
)

EXPECTED_CANONICAL = 19
EXPECTED_CONTRACT = 5


def cases_of(group: TrapGroup) -> tuple[TrapCase, ...]:
    """The cases of one group, in table order."""
    return tuple(case for case in TRAP_CASES if case.group == group)


def verify_case_table() -> None:
    """Fail loudly if the table drifted: duplicate ids or a changed group size.

    Why: the published pass count is "19 canonical plus 5 contract", so a silently
    dropped or duplicated trap would make the result misleading.
    """
    ids = [case.case_id for case in TRAP_CASES]
    if len(ids) != len(set(ids)):
        raise ValueError(f"duplicate trap ids: {sorted(ids)}")
    canonical = len(cases_of("canonical"))
    contract = len(cases_of("contract"))
    if canonical != EXPECTED_CANONICAL:
        raise ValueError(f"expected {EXPECTED_CANONICAL} canonical traps, found {canonical}")
    if contract != EXPECTED_CONTRACT:
        raise ValueError(f"expected {EXPECTED_CONTRACT} contract traps, found {contract}")
    for case in TRAP_CASES:
        if not case.expected.strip():
            raise ValueError(f"{case.case_id} has no expectation")
