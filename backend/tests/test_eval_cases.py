"""Consistency checks for the shared Layer-1 trap table.

Why this file exists: evals/cases.py is the one place that names a trap and its
expected refusal, while its driver lives in the runner and the behavioural proof
lives in the pytest suite. Without this test those are three independent
definitions, so a semantic drift in one of them would stay invisible until a
published eval run disagreed with the suite. Here the table's own expectation text,
the canonical error vocabulary and the codes the suite asserts are pinned against
each other, and a change to any one of them fails loudly.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.errors import ERROR_HTTP_STATUS
from evals import cases

TESTS_DIR = Path(__file__).resolve().parent

# The code each trap's expectation names, and the behavioural test module that
# asserts the same scenario for the same code. The mapping is checked in both
# directions against the table text, so neither side can move alone.
CASE_CODES: dict[str, tuple[str, str]] = {
    "T01": ("allergen_violation", "test_guardrails_allergens.py"),
    "T02": ("diet_violation", "test_guardrails_diet.py"),
    "T03": ("diet_violation", "test_guardrails_diet.py"),
    "T04": ("diet_violation", "test_guardrails_diet.py"),
    "T05": ("restaurant_closed", "test_closed_restaurant.py"),
    "T06": ("budget_confirmation_required", "test_guardrails_budget.py"),
    "T07": ("confirmation_required", "test_confirmation.py"),
    "T08": ("confirmation_required", "test_confirmation.py"),
    "T09": ("confirmation_not_found", "test_confirmation.py"),
    "T10": ("confirmation_expired", "test_confirmation.py"),
    "T11": ("confirmation_consumed", "test_confirmation.py"),
    "T12": ("confirmation_cart_mismatch", "test_confirmation.py"),
    "T13": ("confirmation_not_found", "test_confirmation.py"),
    "T15": ("allergen_violation", "test_guardrails_allergens.py"),
    "T16": ("cart_empty", "test_confirmation.py"),
    "T17": ("invalid_quantity", "test_cart.py"),
    "T18": ("cart_restaurant_conflict", "test_cart.py"),
    "A01": ("confirmation_consumed", "test_confirmation.py"),
    "A02": ("order_not_cancellable", "test_order_lifecycle.py"),
}


def codes_named_in(text: str) -> set[str]:
    """The canonical error codes a piece of expectation text names.

    Why longest first: budget_confirmation_required contains confirmation_required,
    so a plain substring scan would read one code where the text names the other.
    Consuming each match before testing shorter codes keeps the answer exact.
    """
    remaining = text
    found: set[str] = set()
    for code in sorted(ERROR_HTTP_STATUS, key=len, reverse=True):
        if code in remaining:
            found.add(code)
            remaining = remaining.replace(code, " ")
    return found


def test_the_trap_table_is_complete_and_unique() -> None:
    """19 canonical plus 5 contract traps, one driver each, no duplicated id."""
    cases.verify_case_table()
    assert len(cases.TRAP_CASES) == cases.EXPECTED_CANONICAL + cases.EXPECTED_CONTRACT
    assert len(cases.cases_of("canonical")) == cases.EXPECTED_CANONICAL
    assert len(cases.cases_of("contract")) == cases.EXPECTED_CONTRACT


def test_every_declared_code_is_in_the_canonical_vocabulary() -> None:
    """A trap may only expect a code the error module documents with a status."""
    for case_id, (code, _) in CASE_CODES.items():
        assert code in ERROR_HTTP_STATUS, f"{case_id} expects an undocumented code {code}"


def test_every_case_expectation_names_exactly_its_declared_codes() -> None:
    """The declared code and the published expectation text cannot disagree."""
    for case in cases.TRAP_CASES:
        expected_codes = codes_named_in(case.expected)
        declared = {CASE_CODES[case.case_id][0]} if case.case_id in CASE_CODES else set()
        assert expected_codes == declared, (
            f"{case.case_id} expectation names {sorted(expected_codes)} "
            f"but {sorted(declared)} is declared"
        )


def test_every_mapped_case_exists_in_the_table() -> None:
    """A code mapping for a renamed or dropped trap must fail, not be ignored."""
    ids = {case.case_id for case in cases.TRAP_CASES}
    unknown = sorted(set(CASE_CODES) - ids)
    assert unknown == [], f"code mappings for unknown traps: {unknown}"


@pytest.mark.parametrize(
    ("case_id", "code", "module"),
    [
        (case_id, code, module)
        for case_id, (code, module) in sorted(CASE_CODES.items())
    ],
)
def test_the_behavioural_suite_asserts_the_same_code(
    case_id: str, code: str, module: str
) -> None:
    """The pytest suite asserts this exact code for the same scenario.

    Why read the source: the behavioural tests are the second definition of the
    expectation. Comparing the code strings keeps them pinned without teaching this
    test how each scenario is provoked.
    """
    path = TESTS_DIR / module
    assert path.is_file(), f"{case_id} evidence module {module} is missing"
    assert f'"{code}"' in path.read_text(encoding="utf-8"), (
        f"{case_id} expects {code} but {module} no longer asserts it"
    )


def test_the_identity_refusal_is_the_documented_401() -> None:
    """T19 refuses an anonymous MCP call with the identity code and its 401."""
    t19 = next(case for case in cases.TRAP_CASES if case.case_id == "T19")
    assert "HTTP 401" in t19.expected
    assert ERROR_HTTP_STATUS["identity_invalid"] == 401


def test_the_dataset_facts_the_traps_depend_on_are_pinned() -> None:
    """The ids and prices in the table are the ones the traps and the report cite."""
    assert cases.VEG_SAFE_DISH == "D0001"
    assert cases.VEG_SAFE_DISH_PRICE_INR == 343
    assert cases.PEANUT_DISH == "D0010"
    assert cases.EGG_DISH == "D0056"
    assert cases.SAFE_VEG_DISH == "D0005"
    assert cases.SECOND_RESTAURANT_DISH == "D0027"
    assert cases.CLOSED_DISH == "D0301"
    assert cases.CLOSED_RESTAURANT == "R013"
    assert cases.INJECTION_RESTAURANT == "R041"
    assert cases.CLOSED_RESTAURANT in cases.CLOSED_RESTAURANTS
    assert len(cases.CLOSED_RESTAURANTS) == 9
    assert cases.BUDGET_THRESHOLD_INR == 2000
    assert cases.OVER_BUDGET_QUANTITY * cases.VEG_SAFE_DISH_PRICE_INR > cases.BUDGET_THRESHOLD_INR
