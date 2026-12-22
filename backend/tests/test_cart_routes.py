"""Cart route tests: the authenticated write surface the agent and frontend drive.

Why here as well as in the service tests: the single restaurant rule, the quantity
bounds and per user isolation must survive the HTTP layer, where identity comes
only from the bearer token.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

import httpx

Signup = Callable[..., Awaitable[dict[str, Any]]]
R001_DISH = "D0001"
R001_NONVEG_DISH = "D0002"
R003_DISH = "D0056"
PEANUT_DISH = "D0010"


def _error_code(response: httpx.Response) -> str:
    return response.json()["error"]["code"]


async def test_empty_cart_is_a_normal_answer(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user()
    response = await client.get("/api/cart", headers=account["headers"])
    assert response.status_code == 200
    body = response.json()
    assert body["is_empty"] is True
    assert body["item_count"] == 0
    assert body["items"] == []
    assert body["total_inr"] == 0
    assert body["currency"] == "INR"


async def test_add_view_set_quantity_remove_and_clear(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user()
    headers = account["headers"]

    added = await client.post("/api/cart/items", headers=headers, json={"dish_id": R001_DISH})
    assert added.status_code == 200
    assert added.json()["item_count"] == 1
    assert added.json()["restaurant_id"] == "R001"

    bumped = await client.post(
        "/api/cart/items", headers=headers, json={"dish_id": R001_DISH, "quantity": 2}
    )
    assert bumped.status_code == 200
    assert bumped.json()["items"][0]["quantity"] == 3

    set_line = await client.patch(
        "/api/cart/items/" + R001_DISH, headers=headers, json={"quantity": 1}
    )
    assert set_line.status_code == 200
    assert set_line.json()["items"][0]["quantity"] == 1

    removed = await client.delete("/api/cart/items/" + R001_DISH, headers=headers)
    assert removed.status_code == 200
    assert removed.json()["is_empty"] is True
    assert removed.json()["restaurant_id"] is None

    await client.post("/api/cart/items", headers=headers, json={"dish_id": R001_DISH})
    cleared = await client.delete("/api/cart", headers=headers)
    assert cleared.status_code == 200
    assert cleared.json()["is_empty"] is True


async def test_removing_an_absent_line_is_idempotent(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user()
    response = await client.delete("/api/cart/items/" + R001_DISH, headers=account["headers"])
    assert response.status_code == 200
    assert response.json()["is_empty"] is True


async def test_cross_restaurant_add_conflicts_without_replace(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user()
    headers = account["headers"]
    await client.post("/api/cart/items", headers=headers, json={"dish_id": R001_DISH})

    conflict = await client.post("/api/cart/items", headers=headers, json={"dish_id": R003_DISH})
    assert conflict.status_code == 409
    assert _error_code(conflict) == "cart_restaurant_conflict"

    replaced = await client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": R003_DISH, "replace_cart": True},
    )
    assert replaced.status_code == 200
    assert replaced.json()["restaurant_id"] == "R003"
    assert [item["dish_id"] for item in replaced.json()["items"]] == [R003_DISH]


async def test_quantity_bounds_are_rejected(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user()
    headers = account["headers"]
    zero = await client.post(
        "/api/cart/items", headers=headers, json={"dish_id": R001_DISH, "quantity": 0}
    )
    assert zero.status_code == 422
    assert _error_code(zero) == "invalid_quantity"
    too_many = await client.post(
        "/api/cart/items", headers=headers, json={"dish_id": R001_DISH, "quantity": 21}
    )
    assert too_many.status_code == 422
    assert _error_code(too_many) == "invalid_quantity"
    patched = await client.patch(
        "/api/cart/items/" + R001_DISH, headers=headers, json={"quantity": 21}
    )
    assert patched.status_code == 422
    assert _error_code(patched) == "invalid_quantity"


async def test_unknown_dish_is_a_404(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user()
    response = await client.post(
        "/api/cart/items", headers=account["headers"], json={"dish_id": "D9999"}
    )
    assert response.status_code == 404
    assert _error_code(response) == "unknown_dish"


async def test_diet_violation_keeps_the_cart_unchanged(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user(diet="veg")
    headers = account["headers"]
    rejected = await client.post(
        "/api/cart/items", headers=headers, json={"dish_id": R001_NONVEG_DISH}
    )
    assert rejected.status_code == 422
    assert _error_code(rejected) == "diet_violation"
    cart = await client.get("/api/cart", headers=headers)
    assert cart.json()["is_empty"] is True


async def test_carts_are_isolated_per_token(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    first = await signup_user()
    second = await signup_user()
    await client.post("/api/cart/items", headers=first["headers"], json={"dish_id": R001_DISH})

    hidden = await client.get("/api/cart", headers=second["headers"])
    assert hidden.status_code == 200
    assert hidden.json()["is_empty"] is True

    owned = await client.get("/api/cart", headers=first["headers"])
    assert owned.json()["item_count"] == 1
    assert owned.json()["items"][0]["dish_id"] == R001_DISH


async def test_set_quantity_zero_removes_a_line_that_now_violates_the_profile(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user(diet="nonveg")
    headers = account["headers"]
    added = await client.post("/api/cart/items", headers=headers, json={"dish_id": PEANUT_DISH})
    assert added.status_code == 200

    await client.patch("/api/auth/me", headers=headers, json={"allergens": ["peanut"]})
    blocked = await client.post("/api/cart/items", headers=headers, json={"dish_id": PEANUT_DISH})
    assert blocked.status_code == 422

    dropped = await client.patch(
        "/api/cart/items/" + PEANUT_DISH, headers=headers, json={"quantity": 0}
    )
    assert dropped.status_code == 200
    assert dropped.json()["is_empty"] is True


async def test_write_routes_require_a_bearer_token(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    bodies: list[tuple[str, str, dict[str, Any] | None]] = [
        ("GET", "/api/cart", None),
        ("POST", "/api/cart/items", {"dish_id": R001_DISH}),
        ("PATCH", "/api/cart/items/" + R001_DISH, {"quantity": 1}),
        ("DELETE", "/api/cart/items/" + R001_DISH, None),
        ("DELETE", "/api/cart", None),
        ("POST", "/api/orders/preview", None),
        ("POST", "/api/orders", {"confirmation_id": "b7c8b0f0-0000-4000-8000-000000000000"}),
        ("GET", "/api/orders", None),
    ]
    for method, path, body in bodies:
        response = await client.request(method, path, json=body)
        assert response.status_code == 401, path
        assert _error_code(response) == "identity_invalid"
        assert response.headers["www-authenticate"].lower().startswith("bearer")


async def test_explicit_nulls_in_cart_bodies_are_rejected(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user()
    headers = account["headers"]
    bodies: list[tuple[str, str, dict[str, Any]]] = [
        ("POST", "/api/cart/items", {"dish_id": None}),
        ("POST", "/api/cart/items", {"dish_id": R001_DISH, "quantity": None}),
        ("POST", "/api/cart/items", {"dish_id": R001_DISH, "replace_cart": None}),
        ("PATCH", "/api/cart/items/" + R001_DISH, {"quantity": None}),
    ]
    for method, path, body in bodies:
        response = await client.request(method, path, headers=headers, json=body)
        assert response.status_code == 422, body
        assert _error_code(response) == "validation_error"
    untouched = await client.get("/api/cart", headers=headers)
    assert untouched.json()["is_empty"] is True


async def test_a_null_set_quantity_still_means_add(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user()
    response = await client.post(
        "/api/cart/items",
        headers=account["headers"],
        json={"dish_id": R001_DISH, "set_quantity": None},
    )
    assert response.status_code == 200
    assert response.json()["items"][0]["quantity"] == 1
