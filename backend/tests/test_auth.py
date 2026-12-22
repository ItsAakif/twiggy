"""Auth tests: signup, login, the bearer gate and how a password is stored.

Why through HTTP: the surface the evaluators, the MCP client and the frontend
consume is the REST contract, so identity is asserted end to end rather than
against the helper functions that implement it.
"""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import base64
import json

import httpx
import jwt
import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import security
from app.core.config import Settings

Signup = Callable[..., Awaitable[dict[str, Any]]]
PASSWORD = "correct-horse-9"
CITIES_URL = "/api/cities"


async def _city_centre(client: httpx.AsyncClient, name: str) -> dict[str, Any]:
    """Read a city centre from the API so coordinate expectations come from the DB."""
    body = (await client.get(CITIES_URL)).json()
    return next(city for city in body["cities"] if city["name"] == name)


async def test_signup_returns_only_a_token(seeded_db: None, client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/api/auth/signup",
        json={"email": "newcomer@example.com", "password": PASSWORD, "diet": "veg"},
    )
    assert response.status_code == 201
    assert set(response.json()) == {"token"}
    assert response.json()["token"].count(".") == 2


async def test_signup_token_works_on_me(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user(
        diet="veg",
        city="Mumbai",
        default_budget_inr=400,
        display_name="Aakif",
        allergens=["peanut"],
    )
    response = await client.get("/api/auth/me", headers=account["headers"])
    assert response.status_code == 200
    body = response.json()
    assert body["email"] == account["email"]
    assert body["source"] == "signup"
    assert body["diet"] == "veg"
    assert body["allergens"] == ["peanut"]
    assert body["city"] == "Mumbai"
    assert body["default_budget_inr"] == 400
    assert body["display_name"] == "Aakif"
    assert body["phone"] is None
    centre = await _city_centre(client, "Mumbai")
    assert (body["lat"], body["lng"]) == (centre["lat"], centre["lng"])


async def test_signup_defaults_to_bengaluru_when_city_is_absent(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user()
    body = (await client.get("/api/auth/me", headers=account["headers"])).json()
    assert body["city"] == "Bengaluru"
    assert body["diet"] == "nonveg"
    assert body["allergens"] == []


async def test_password_is_hashed_in_the_users_row(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup, db_session: AsyncSession
) -> None:
    account = await signup_user()
    stored = (
        await db_session.execute(
            text("SELECT password_hash FROM users WHERE lower(email) = :email"),
            {"email": account["email"]},
        )
    ).scalar_one()
    assert stored != PASSWORD
    assert stored.startswith("$argon2id$")
    assert security.verify_password(PASSWORD, stored)
    body = (await client.get("/api/auth/me", headers=account["headers"])).json()
    assert "password" not in body
    assert "password_hash" not in body


async def test_login_returns_a_usable_token(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user(diet="jain")
    response = await client.post(
        "/api/auth/login",
        json={"email": account["email"].upper(), "password": PASSWORD},
    )
    assert response.status_code == 200
    assert set(response.json()) == {"token"}
    headers = {"Authorization": f"Bearer {response.json()['token']}"}
    me = await client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["diet"] == "jain"


async def test_wrong_password_and_unknown_email_are_indistinguishable(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user()
    wrong = await client.post(
        "/api/auth/login", json={"email": account["email"], "password": "wrong-password-1"}
    )
    unknown = await client.post(
        "/api/auth/login", json={"email": "nobody@example.com", "password": "wrong-password-1"}
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert wrong.json()["error"]["code"] == "identity_invalid"
    assert wrong.headers["www-authenticate"].lower().startswith("bearer")
    assert unknown.headers["www-authenticate"].lower().startswith("bearer")


async def test_inactive_user_cannot_use_an_existing_token(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup, db_session: AsyncSession
) -> None:
    account = await signup_user()
    await db_session.execute(
        text("UPDATE users SET is_active = false WHERE lower(email) = :email"),
        {"email": account["email"]},
    )
    response = await client.get("/api/auth/me", headers=account["headers"])
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "identity_invalid"
    login = await client.post(
        "/api/auth/login", json={"email": account["email"], "password": PASSWORD}
    )
    assert login.status_code == 401


async def test_duplicate_email_is_a_conflict(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user()
    duplicate = await client.post(
        "/api/auth/signup", json={"email": account["email"].upper(), "password": PASSWORD}
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "email_taken"


async def test_missing_authorization_header_challenges_the_client(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    response = await client.get("/api/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "identity_invalid"
    assert response.headers["www-authenticate"].lower().startswith("bearer")


async def test_malformed_and_wrong_scheme_tokens_are_rejected(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    for value in ("Bearer not-a-token", "Bearer", "Token abc.def.ghi", "Basic abc"):
        response = await client.get("/api/auth/me", headers={"Authorization": value})
        assert response.status_code == 401, value
        assert response.json()["error"]["code"] == "identity_invalid"


async def test_expired_token_is_rejected(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user()
    claims = security.decode_access_token(account["token"])
    expired = security.create_access_token(uuid.UUID(claims["sub"]), ttl_minutes=-5)
    response = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "identity_invalid"


async def test_token_with_another_type_is_rejected(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup, settings: Settings
) -> None:
    account = await signup_user()
    claims = security.decode_access_token(account["token"])
    now = dt.datetime.now(dt.timezone.utc)
    forged = jwt.encode(
        {
            "sub": claims["sub"],
            "typ": "refresh",
            "iat": now,
            "exp": now + dt.timedelta(minutes=5),
            "iss": settings.jwt_issuer,
            "aud": settings.jwt_audience,
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    response = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {forged}"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "identity_invalid"


async def test_token_for_a_deleted_user_is_rejected(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    orphan = security.create_access_token(uuid.uuid4())
    response = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {orphan}"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "identity_invalid"


async def test_signup_rejects_a_truly_unknown_diet(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    response = await client.post(
        "/api/auth/signup",
        json={"email": "pescatarian@example.com", "password": PASSWORD, "diet": "pescatarian"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


@pytest.mark.parametrize(
    ("sent", "stored"),
    [
        pytest.param("veg", "veg", id="canonical-veg"),
        pytest.param("jain", "jain", id="canonical-jain"),
        pytest.param("eggetarian", "eggetarian", id="canonical-eggetarian"),
        pytest.param("nonveg", "nonveg", id="canonical-nonveg"),
        pytest.param("non-veg", "nonveg", id="alias-non-veg"),
        pytest.param("vegetarian", "veg", id="alias-vegetarian"),
        pytest.param("egg", "eggetarian", id="alias-egg"),
    ],
)
async def test_signup_accepts_canonical_diets_and_the_plan_aliases(
    seeded_db: None,
    client: httpx.AsyncClient,
    signup_user: Signup,
    sent: str,
    stored: str,
) -> None:
    account = await signup_user(diet=sent)
    body = (await client.get("/api/auth/me", headers=account["headers"])).json()
    assert body["diet"] == stored


async def test_signup_rejects_an_unknown_allergen(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    response = await client.post(
        "/api/auth/signup",
        json={"email": "allergy@example.com", "password": PASSWORD, "allergens": ["sugar"]},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_signup_rejects_a_short_password_and_an_unknown_field(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    short = await client.post(
        "/api/auth/signup", json={"email": "short@example.com", "password": "short"}
    )
    assert short.status_code == 422
    assert short.json()["error"]["code"] == "validation_error"
    extra = await client.post(
        "/api/auth/signup",
        json={"email": "extra@example.com", "password": PASSWORD, "user_id": str(uuid.uuid4())},
    )
    assert extra.status_code == 422
    assert extra.json()["error"]["code"] == "validation_error"


async def test_signup_rejects_half_a_coordinate_pair(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    response = await client.post(
        "/api/auth/signup",
        json={"email": "half@example.com", "password": PASSWORD, "lat": 12.9},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_signup_stores_an_unknown_city_raw_and_falls_back(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user(city="Atlantis")
    body = (await client.get("/api/auth/me", headers=account["headers"])).json()
    assert body["city"] == "Atlantis"
    assert body["city_resolution"] == "fallback"
    assert (body["lat"], body["lng"]) == (12.9716, 77.5946)


async def test_signup_accepts_explicit_coordinates(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user(city="Pune", lat=18.5204, lng=73.8567)
    body = (await client.get("/api/auth/me", headers=account["headers"])).json()
    assert body["city"] == "Pune"
    assert (body["lat"], body["lng"]) == (18.5204, 73.8567)


NULL_REJECTED_CASES = [
    pytest.param({"diet": None}, id="diet"),
    pytest.param({"allergens": None}, id="allergens"),
    pytest.param({"city": None}, id="city"),
    pytest.param({"lat": None, "lng": None}, id="both-coordinates"),
    pytest.param({"lat": None}, id="lat"),
    pytest.param({"lng": None}, id="lng"),
]


@pytest.mark.parametrize("body", NULL_REJECTED_CASES)
async def test_patch_me_rejects_an_explicit_null_on_a_required_column(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup, body: dict[str, Any]
) -> None:
    account = await signup_user(city="Mumbai")
    response = await client.patch("/api/auth/me", headers=account["headers"], json=body)
    assert response.status_code == 422, body
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert set(error) == {"code", "message", "details"}


async def test_null_city_never_resets_the_stored_city_or_coordinates(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user(city="Mumbai")
    before = (await client.get("/api/auth/me", headers=account["headers"])).json()
    rejected = await client.patch(
        "/api/auth/me", headers=account["headers"], json={"city": None}
    )
    assert rejected.status_code == 422
    after = (await client.get("/api/auth/me", headers=account["headers"])).json()
    assert (after["city"], after["lat"], after["lng"], after["city_resolution"]) == (
        before["city"],
        before["lat"],
        before["lng"],
        before["city_resolution"],
    )


async def test_patch_me_can_still_clear_the_nullable_columns(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    account = await signup_user(
        display_name="Aakif", address_line="12 Residency Road", default_budget_inr=350
    )
    await client.patch(
        "/api/auth/me", headers=account["headers"], json={"phone": "+91 90000 00000"}
    )
    cleared = await client.patch(
        "/api/auth/me",
        headers=account["headers"],
        json={
            "display_name": None,
            "phone": None,
            "address_line": None,
            "default_budget_inr": None,
        },
    )
    assert cleared.status_code == 200
    body = cleared.json()
    assert body["display_name"] is None
    assert body["phone"] is None
    assert body["address_line"] is None
    assert body["default_budget_inr"] is None
    assert body["diet"] == "nonveg"
    assert body["city"] == "Bengaluru"


def _unsecured_token(algorithm: str) -> str:
    """Build a token whose header claims another algorithm, keeping its payload."""
    now = dt.datetime.now(dt.timezone.utc)

    def encode(value: dict[str, Any]) -> str:
        raw = json.dumps(value, separators=(",", ":")).encode()
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    payload = encode(
        {
            "sub": str(uuid.uuid4()),
            "typ": "access",
            "iat": int(now.timestamp()),
            "exp": int((now + dt.timedelta(minutes=5)).timestamp()),
        }
    )
    return ".".join([encode({"alg": algorithm, "typ": "JWT"}), payload, "signature"])


async def test_unsigned_and_resealed_tokens_are_rejected(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    now = dt.datetime.now(dt.timezone.utc)
    unsigned = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "typ": "access",
            "iat": now,
            "exp": now + dt.timedelta(minutes=5),
        },
        "",
        algorithm="none",
    )
    for token in (unsigned, _unsecured_token("RS256"), _unsecured_token("HS512")):
        response = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "identity_invalid"


@pytest.mark.parametrize(
    ("issuer", "audience"),
    [
        pytest.param("someone-else", None, id="wrong-issuer"),
        pytest.param(None, "another-api", id="wrong-audience"),
    ],
)
async def test_tokens_with_the_wrong_issuer_or_audience_are_rejected(
    seeded_db: None,
    client: httpx.AsyncClient,
    signup_user: Signup,
    settings: Settings,
    issuer: str | None,
    audience: str | None,
) -> None:
    account = await signup_user()
    claims = security.decode_access_token(account["token"])
    now = dt.datetime.now(dt.timezone.utc)
    forged = jwt.encode(
        {
            "sub": claims["sub"],
            "typ": "access",
            "iat": now,
            "exp": now + dt.timedelta(minutes=5),
            "iss": issuer or settings.jwt_issuer,
            "aud": audience or settings.jwt_audience,
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    response = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {forged}"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "identity_invalid"


def test_settings_pin_the_jwt_algorithm_to_hs256(settings: Settings) -> None:
    assert settings.jwt_algorithm == "HS256"
    with pytest.raises(ValidationError):
        Settings(jwt_algorithm="RS256")


async def test_diet_vegan_is_refused_on_intake_and_on_profile_edit(
    seeded_db: None, client: httpx.AsyncClient, signup_user: Signup
) -> None:
    """Why: veg permits dairy and egg, so mapping vegan onto it risked serving it."""
    signup = await client.post(
        "/api/auth/signup",
        json={"email": "vegan@example.com", "password": PASSWORD, "diet": "vegan"},
    )
    assert signup.status_code == 422
    assert signup.json()["error"]["code"] == "validation_error"

    account = await signup_user()
    patched = await client.patch(
        "/api/auth/me", headers=account["headers"], json={"diet": "vegan"}
    )
    assert patched.status_code == 422
    assert patched.json()["error"]["code"] == "validation_error"
    unchanged = (await client.get("/api/auth/me", headers=account["headers"])).json()
    assert unchanged["diet"] == "nonveg"
