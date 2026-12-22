"""Profile tests: PATCH /me and the fact that edits reach the guardrails at once.

Why over HTTP twice: the profile is written through one request and enforced
through the next, which is the only way to prove the dependency rebuilds the
caller context from the database instead of caching it.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

import httpx

Signup = Callable[..., Awaitable[dict[str, Any]]]
PEANUT_DISH = "D0010"
PEANUT_ALLERGEN_MESSAGE = "peanut"


def _error_code(response: httpx.Response) -> str:
    return response.json()["error"]["code"]


async def test_patch_changes_diet_and_allergens(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user(diet="nonveg")
    patched = await client.patch(
        "/api/auth/me",
        headers=account["headers"],
        json={"diet": "jain", "allergens": ["dairy", "soy"]},
    )
    assert patched.status_code == 200
    assert patched.json()["diet"] == "jain"
    assert patched.json()["allergens"] == ["dairy", "soy"]
    refetched = await client.get("/api/auth/me", headers=account["headers"])
    assert refetched.json()["diet"] == "jain"
    assert refetched.json()["allergens"] == ["dairy", "soy"]


async def test_patch_updates_contact_and_budget_fields(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user()
    patched = await client.patch(
        "/api/auth/me",
        headers=account["headers"],
        json={
            "display_name": "Aakif",
            "phone": "+91 90000 00000",
            "default_budget_inr": 350,
            "address_line": "12 Residency Road",
        },
    )
    assert patched.status_code == 200
    body = patched.json()
    assert body["display_name"] == "Aakif"
    assert body["phone"] == "+91 90000 00000"
    assert body["default_budget_inr"] == 350
    assert body["address_line"] == "12 Residency Road"


async def test_patch_city_keeps_the_raw_name_and_moves_the_coordinates(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user(city="Bengaluru")
    patched = await client.patch(
        "/api/auth/me", headers=account["headers"], json={"city": "bombay"}
    )
    assert patched.status_code == 200
    centre = next(
        city
        for city in (await client.get("/api/cities")).json()["cities"]
        if city["name"] == "Mumbai"
    )
    body = patched.json()
    assert body["city"] == "bombay"
    assert body["city_resolution"] == "alias"
    assert (body["lat"], body["lng"]) == (centre["lat"], centre["lng"])


async def test_patch_city_reports_exact_and_fallback_resolutions(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user(city="Pune")
    exact = await client.patch(
        "/api/auth/me", headers=account["headers"], json={"city": "Hyderabad"}
    )
    assert exact.json()["city"] == "Hyderabad"
    assert exact.json()["city_resolution"] == "exact"
    fallback = await client.patch(
        "/api/auth/me", headers=account["headers"], json={"city": "Atlantis"}
    )
    assert fallback.status_code == 200
    body = fallback.json()
    assert body["city"] == "Atlantis"
    assert body["city_resolution"] == "fallback"
    assert (body["lat"], body["lng"]) == (12.9716, 77.5946)


async def test_patch_diet_accepts_the_plan_aliases(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user()
    aliased = await client.patch(
        "/api/auth/me", headers=account["headers"], json={"diet": "vegetarian"}
    )
    assert aliased.status_code == 200
    assert aliased.json()["diet"] == "veg"
    non_veg = await client.patch(
        "/api/auth/me", headers=account["headers"], json={"diet": "non-veg"}
    )
    assert non_veg.json()["diet"] == "nonveg"


async def test_new_allergy_blocks_the_allergen_dish_immediately(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user(diet="nonveg")
    allowed = await client.post(
        "/api/cart/items", headers=account["headers"], json={"dish_id": PEANUT_DISH}
    )
    assert allowed.status_code == 200

    patched = await client.patch(
        "/api/auth/me", headers=account["headers"], json={"allergens": ["peanut"]}
    )
    assert patched.status_code == 200

    await client.delete("/api/cart", headers=account["headers"])
    blocked = await client.post(
        "/api/cart/items", headers=account["headers"], json={"dish_id": PEANUT_DISH}
    )
    assert blocked.status_code == 422
    assert _error_code(blocked) == "allergen_violation"
    assert PEANUT_ALLERGEN_MESSAGE in blocked.text


async def test_diet_change_blocks_a_now_forbidden_dish(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user(diet="nonveg")
    await client.delete("/api/cart", headers=account["headers"])
    patched = await client.patch(
        "/api/auth/me", headers=account["headers"], json={"diet": "veg"}
    )
    assert patched.status_code == 200
    blocked = await client.post(
        "/api/cart/items", headers=account["headers"], json={"dish_id": "D0002"}
    )
    assert blocked.status_code == 422
    assert _error_code(blocked) == "diet_violation"


async def test_patch_rejects_an_unknown_allergen_and_diet(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user()
    bad_allergen = await client.patch(
        "/api/auth/me", headers=account["headers"], json={"allergens": ["sugar"]}
    )
    assert bad_allergen.status_code == 422
    assert _error_code(bad_allergen) == "validation_error"
    bad_diet = await client.patch(
        "/api/auth/me", headers=account["headers"], json={"diet": "pescatarian"}
    )
    assert bad_diet.status_code == 422
    assert _error_code(bad_diet) == "validation_error"
    bad_field = await client.patch(
        "/api/auth/me", headers=account["headers"], json={"source": "eval"}
    )
    assert bad_field.status_code == 422
    assert _error_code(bad_field) == "validation_error"


async def test_profile_requires_a_bearer_token(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    response = await client.patch("/api/auth/me", json={"diet": "veg"})
    assert response.status_code == 401
    assert _error_code(response) == "identity_invalid"


async def test_profile_is_also_served_on_the_planned_path(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user(diet="eggetarian")
    read = await client.get("/api/profile", headers=account["headers"])
    assert read.status_code == 200
    assert read.json()["diet"] == "eggetarian"
    patched = await client.patch(
        "/api/profile", headers=account["headers"], json={"diet": "veg"}
    )
    assert patched.status_code == 200
    assert patched.json()["diet"] == "veg"
