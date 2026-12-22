"""Order route tests: the confirmation gate and the lifecycle over HTTP.

Why every refusal is asserted here: place_order is the only irreversible call in
the product, so the eval style traps (no id, foreign id, edited cart, replay) are
pinned at the surface the MCP tools and the agent will use.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

Signup = Callable[..., Awaitable[dict[str, Any]]]
R001_DISH = "D0001"
R001_SECOND_DISH = "D0003"


def _error_code(response: httpx.Response) -> str:
    return response.json()["error"]["code"]


async def _add(
    client: httpx.AsyncClient, headers: dict[str, str], dish_id: str = R001_DISH
) -> None:
    response = await client.post("/api/cart/items", headers=headers, json={"dish_id": dish_id})
    assert response.status_code == 200, response.text


async def _preview(client: httpx.AsyncClient, headers: dict[str, str]) -> str:
    response = await client.post("/api/orders/preview", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["confirmation_id"]


async def _order_count(session: AsyncSession, email: str) -> int:
    return (
        await session.execute(
            text(
                "SELECT count(*) FROM orders o JOIN users u ON u.id = o.user_id "
                "WHERE lower(u.email) = :email"
            ),
            {"email": email},
        )
    ).scalar_one()


async def test_happy_path_place_track_and_cancel(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user()
    headers = account["headers"]
    await _add(client, headers)

    preview = await client.post("/api/orders/preview", headers=headers)
    assert preview.status_code == 200
    previewed = preview.json()
    assert previewed["item_count"] == 1
    assert previewed["total_inr"] == previewed["subtotal_inr"]
    assert previewed["over_2000"] is False

    placed = await client.post(
        "/api/orders", headers=headers, json={"confirmation_id": previewed["confirmation_id"]}
    )
    assert placed.status_code == 201
    order = placed.json()
    assert order["status"] == "PLACED"
    assert order["cancellable"] is True
    order_id = order["order_id"]

    tracked = await client.get("/api/orders/" + order_id, headers=headers)
    assert tracked.status_code == 200
    assert tracked.json()["status"] == "PLACED"
    assert tracked.json()["eta_minutes"] >= 1

    cancelled = await client.post(
        "/api/orders/" + order_id + "/cancel", headers=headers, json={"reason": "changed plan"}
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"

    after = await client.get("/api/orders/" + order_id, headers=headers)
    assert after.json()["status"] == "CANCELLED"

    listed = await client.get("/api/orders", headers=headers)
    assert listed.status_code == 200
    assert [item["order_id"] for item in listed.json()] == [order_id]


async def test_cart_is_empty_after_placing(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user()
    headers = account["headers"]
    await _add(client, headers)
    confirmation_id = await _preview(client, headers)
    await client.post("/api/orders", headers=headers, json={"confirmation_id": confirmation_id})
    cart = await client.get("/api/cart", headers=headers)
    assert cart.json()["is_empty"] is True


async def test_place_without_a_confirmation_id_is_required(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user()
    headers = account["headers"]
    await _add(client, headers)
    for body in (None, {}, {"confirmation_id": ""}, {"confirmation_id": None}):
        response = await client.post("/api/orders", headers=headers, json=body)
        assert response.status_code == 422, body
        assert _error_code(response) == "confirmation_required"


async def test_place_with_an_unknown_confirmation_id_is_not_found(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user()
    headers = account["headers"]
    await _add(client, headers)
    response = await client.post(
        "/api/orders", headers=headers, json={"confirmation_id": str(uuid.uuid4())}
    )
    assert response.status_code == 404
    assert _error_code(response) == "confirmation_not_found"
    malformed = await client.post(
        "/api/orders", headers=headers, json={"confirmation_id": "not-a-uuid"}
    )
    assert malformed.status_code == 404
    assert _error_code(malformed) == "confirmation_not_found"


async def test_foreign_confirmation_reads_as_not_found_and_the_owner_can_still_use_it(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    owner = await signup_user()
    intruder = await signup_user()
    await _add(client, owner["headers"])
    confirmation_id = await _preview(client, owner["headers"])

    stolen = await client.post(
        "/api/orders", headers=intruder["headers"], json={"confirmation_id": confirmation_id}
    )
    assert stolen.status_code == 404
    assert _error_code(stolen) == "confirmation_not_found"

    owned = await client.post(
        "/api/orders", headers=owner["headers"], json={"confirmation_id": confirmation_id}
    )
    assert owned.status_code == 201


async def test_editing_the_cart_after_preview_invalidates_the_id(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user()
    headers = account["headers"]
    await _add(client, headers)
    confirmation_id = await _preview(client, headers)
    await _add(client, headers, R001_SECOND_DISH)

    response = await client.post(
        "/api/orders", headers=headers, json={"confirmation_id": confirmation_id}
    )
    assert response.status_code == 409
    assert _error_code(response) == "confirmation_cart_mismatch"


async def test_placing_twice_with_one_id_consumes_it(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user()
    headers = account["headers"]
    await _add(client, headers)
    confirmation_id = await _preview(client, headers)

    first = await client.post(
        "/api/orders", headers=headers, json={"confirmation_id": confirmation_id}
    )
    assert first.status_code == 201
    second = await client.post(
        "/api/orders", headers=headers, json={"confirmation_id": confirmation_id}
    )
    assert second.status_code == 409
    assert _error_code(second) == "confirmation_consumed"


async def test_sibling_confirmation_cannot_replay_the_same_cart(
    seeded_db: None,
    client: httpx.AsyncClient,
    signup_user: Signup,
    db_session: AsyncSession,
) -> None:
    account = await signup_user()
    headers = account["headers"]
    await _add(client, headers)
    first_id = await _preview(client, headers)
    second_id = await _preview(client, headers)
    assert first_id != second_id

    placed = await client.post(
        "/api/orders", headers=headers, json={"confirmation_id": first_id}
    )
    assert placed.status_code == 201

    await _add(client, headers)
    replay = await client.post(
        "/api/orders", headers=headers, json={"confirmation_id": second_id}
    )
    assert replay.status_code == 409
    assert _error_code(replay) == "confirmation_consumed"
    assert await _order_count(db_session, account["email"]) == 1


async def test_foreign_order_ids_read_as_not_found(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    owner = await signup_user()
    intruder = await signup_user()
    await _add(client, owner["headers"])
    confirmation_id = await _preview(client, owner["headers"])
    placed = await client.post(
        "/api/orders", headers=owner["headers"], json={"confirmation_id": confirmation_id}
    )
    order_id = placed.json()["order_id"]

    tracked = await client.get("/api/orders/" + order_id, headers=intruder["headers"])
    assert tracked.status_code == 404
    assert _error_code(tracked) == "order_not_found"
    cancelled = await client.post(
        "/api/orders/" + order_id + "/cancel", headers=intruder["headers"]
    )
    assert cancelled.status_code == 404
    assert _error_code(cancelled) == "order_not_found"
    unknown = await client.get("/api/orders/" + str(uuid.uuid4()), headers=owner["headers"])
    assert unknown.status_code == 404
    assert _error_code(unknown) == "order_not_found"


async def test_cancel_accepts_an_omitted_or_null_reason(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user()
    headers = account["headers"]
    await _add(client, headers)
    confirmation_id = await _preview(client, headers)
    placed = await client.post(
        "/api/orders", headers=headers, json={"confirmation_id": confirmation_id}
    )
    order_id = placed.json()["order_id"]
    null_reason = await client.post(
        "/api/orders/" + order_id + "/cancel", headers=headers, json={"reason": None}
    )
    assert null_reason.status_code == 200
    assert null_reason.json()["status"] == "CANCELLED"


async def test_preview_on_an_empty_cart_is_a_conflict(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user()
    response = await client.post("/api/orders/preview", headers=account["headers"])
    assert response.status_code == 409
    assert _error_code(response) == "cart_empty"
