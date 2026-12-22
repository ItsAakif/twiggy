"""Account routes: signup, login and the caller's own profile.

Why in app/core: identity is the infrastructure the commerce and MCP modules read,
so the routes that create and edit it sit next to the security primitives and no
commerce service has to learn how a password is stored.
"""

from __future__ import annotations

import re
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce import restaurants
from app.commerce.schemas import StrictModel
from app.core import security
from app.core.db import get_session
from app.core.enums import (
    ALLERGENS,
    Diet,
    is_known_allergen,
    normalize_allergens,
    normalize_diet,
)
from app.core.errors import AppError

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# The one constraint whose violation is a client error rather than a server fault.
USERS_EMAIL_CONSTRAINT = "users_email_key"
PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 256
DEFAULT_DIET: Diet = "nonveg"

INSERT_USER_SQL = """
INSERT INTO users (source, email, password_hash)
VALUES ('signup', :email, :password_hash)
RETURNING id
"""

INSERT_PROFILE_SQL = """
INSERT INTO user_profiles (
    user_id, display_name, diet, allergens, default_budget_inr, address_line, city, lat, lng
) VALUES (
    :user_id, :display_name, :diet, CAST(:allergens AS text[]), :default_budget_inr,
    :address_line, :city, :lat, :lng
)
"""

LOGIN_SQL = """
SELECT id, password_hash, is_active
FROM users
WHERE source = 'signup' AND lower(email) = :email
"""

# Fields the profile table declares NOT NULL; an explicit null cannot clear them and
# would otherwise reach SQL and surface as an unhandled server error.
NON_NULLABLE_PROFILE_FIELDS = ("diet", "allergens", "city", "lat", "lng")

# Only these column names may appear in a generated UPDATE, and they match the
# request model field names one to one, so an unknown field can never reach SQL.
UPDATABLE_COLUMNS = (
    "display_name",
    "phone",
    "diet",
    "allergens",
    "default_budget_inr",
    "address_line",
    "city",
    "lat",
    "lng",
)

router = APIRouter(prefix="/api/auth", tags=["auth"])
# The architecture plan also lists the profile at /api/profile; both paths share
# one handler so the frontend and the plan cannot drift apart.
profile_router = APIRouter(prefix="/api", tags=["auth"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]


class TokenResponse(BaseModel):
    """The only successful auth body: a bearer token and nothing else."""

    token: str


class ProfileResponse(BaseModel):
    """A user's own profile, the only place account fields are echoed back."""

    email: str | None
    source: str
    display_name: str | None
    phone: str | None
    diet: str
    allergens: list[str]
    default_budget_inr: int | None
    address_line: str | None
    city: str
    lat: float
    lng: float
    city_resolution: str


def _clean_email(value: str) -> str:
    """Lowercase and trim the address so one mailbox cannot become several accounts."""
    email = value.strip().lower()
    if not EMAIL_PATTERN.match(email):
        raise ValueError("email must look like name@example.com")
    return email


def _strict_allergens(values: list[str]) -> list[str]:
    """Refuse allergens outside the dataset vocabulary.

    Why strict here and lenient on the eval token: a signed up user is choosing a
    safety setting and a typo silently dropped would hide a real allergy, while the
    evaluation contract must never fail on an unknown string.
    """
    normalized = normalize_allergens(values)
    unknown = [item for item in normalized if not is_known_allergen(item)]
    if unknown:
        raise ValueError(
            f"unknown allergen {', '.join(unknown)}; expected any of {', '.join(ALLERGENS)}"
        )
    return normalized


class SignupRequest(StrictModel):
    """Signup body; coordinates are optional because the city centre stands in for them."""

    email: str
    password: str = Field(min_length=PASSWORD_MIN_LENGTH, max_length=PASSWORD_MAX_LENGTH)
    display_name: str | None = Field(default=None, max_length=120)
    diet: str = DEFAULT_DIET
    allergens: list[str] = Field(default_factory=list)
    city: str | None = None
    default_budget_inr: int | None = Field(default=None, ge=1)
    address_line: str | None = Field(default=None, max_length=240)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        return _clean_email(value)

    @field_validator("diet")
    @classmethod
    def _diet(cls, value: str) -> str:
        """Accept the plan's diet aliases such as vegetarian or non-veg, and nothing else."""
        return normalize_diet(value)

    @field_validator("allergens")
    @classmethod
    def _allergens(cls, value: list[str]) -> list[str]:
        return _strict_allergens(value)

    @field_validator("city", "address_line", "display_name")
    @classmethod
    def _blank_to_none(cls, value: str | None) -> str | None:
        """Treat an empty string as absent so the city default and NULL columns apply."""
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @model_validator(mode="after")
    def _coordinates_together(self) -> "SignupRequest":
        if (self.lat is None) != (self.lng is None):
            raise ValueError("lat and lng must be sent together or not at all")
        return self


class LoginRequest(StrictModel):
    """Login body; the password is only ever compared, never stored again."""

    email: str
    password: str = Field(min_length=1, max_length=PASSWORD_MAX_LENGTH)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        return _clean_email(value)


class ProfileUpdateRequest(StrictModel):
    """Partial profile edit.

    An absent field keeps its stored value; an explicit null clears a nullable
    column and is refused for a NOT NULL one.
    """

    display_name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=32)
    diet: str | None = None
    allergens: list[str] | None = None
    default_budget_inr: int | None = Field(default=None, ge=1)
    address_line: str | None = Field(default=None, max_length=240)
    city: str | None = None
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)

    @field_validator("diet")
    @classmethod
    def _diet(cls, value: str | None) -> str | None:
        return None if value is None else normalize_diet(value)

    @field_validator("allergens")
    @classmethod
    def _allergens(cls, value: list[str] | None) -> list[str] | None:
        return None if value is None else _strict_allergens(value)

    @field_validator("display_name", "phone", "city", "address_line")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None

    @model_validator(mode="after")
    def _coordinates_together(self) -> "ProfileUpdateRequest":
        if (self.lat is None) != (self.lng is None):
            raise ValueError("lat and lng must be sent together or not at all")
        return self

    @model_validator(mode="after")
    def _no_explicit_null_on_required_fields(self) -> "ProfileUpdateRequest":
        """Refuse an explicit null for a NOT NULL column, and note that null is not "keep".

        Why: these columns cannot be cleared, so a null must be a 422 rather than a
        database error, and a null city must never stand in for a silent reset to the
        default centre. Omitting the field is how a caller keeps the stored value.
        """
        nulls = [
            name
            for name in NON_NULLABLE_PROFILE_FIELDS
            if name in self.model_fields_set and getattr(self, name) is None
        ]
        if nulls:
            raise ValueError(
                f"{', '.join(nulls)} cannot be null; omit the field to keep the stored value"
            )
        return self


def _profile_response(account: security.Account) -> ProfileResponse:
    """Serialise the account snapshot the request already loaded from the database."""
    return ProfileResponse(
        email=account.email,
        source=account.source,
        display_name=account.display_name,
        phone=account.phone,
        diet=account.diet,
        allergens=list(account.allergens),
        default_budget_inr=account.default_budget_inr,
        address_line=account.address_line,
        city=account.city,
        lat=account.lat,
        lng=account.lng,
        city_resolution=account.city_resolution,
    )


def is_duplicate_email(exc: IntegrityError) -> bool:
    """Report whether the violated constraint is the users email unique index.

    Why check the constraint name: any other integrity failure is a server fault,
    and reporting it as email_taken would hide a real bug behind a 409.
    """
    diag = getattr(exc.orig, "diag", None)
    return getattr(diag, "constraint_name", None) == USERS_EMAIL_CONSTRAINT


@router.post("/signup", response_model=TokenResponse, status_code=201)
async def signup(payload: SignupRequest, session: SessionDep) -> TokenResponse:
    """Create an account and its profile together, then hand back an access token."""
    # The raw requested city is stored; the resolution only supplies coordinates.
    resolution = await restaurants.resolve_city(session, payload.city)
    lat = payload.lat if payload.lat is not None else resolution.lat
    lng = payload.lng if payload.lng is not None else resolution.lng
    password_hash = security.hash_password(payload.password)

    exists = (
        await session.execute(
            text("SELECT 1 FROM users WHERE lower(email) = :email"), {"email": payload.email}
        )
    ).first()
    if exists is not None:
        raise AppError("email_taken", "an account with that email already exists")

    try:
        # Why a savepoint: a unique violation on the insert must not poison the
        # request transaction, which still has to render a 409 for the client.
        async with session.begin_nested():
            user_id: uuid.UUID = (
                await session.execute(
                    text(INSERT_USER_SQL),
                    {"email": payload.email, "password_hash": password_hash},
                )
            ).scalar_one()
            await session.execute(
                text(INSERT_PROFILE_SQL),
                {
                    "user_id": user_id,
                    "display_name": payload.display_name,
                    "diet": payload.diet,
                    "allergens": list(payload.allergens),
                    "default_budget_inr": payload.default_budget_inr,
                    "address_line": payload.address_line,
                    "city": resolution.requested,
                    "lat": lat,
                    "lng": lng,
                },
            )
    except IntegrityError as exc:
        if not is_duplicate_email(exc):
            raise
        raise AppError("email_taken", "an account with that email already exists") from exc

    return TokenResponse(token=security.create_access_token(user_id))


@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest, session: SessionDep) -> TokenResponse:
    """Exchange credentials for a token.

    An unknown email, a wrong password and a deactivated account answer with the
    same 401 on purpose, and an unknown email still pays for one hash comparison so
    response timing does not reveal which accounts exist.
    """
    row = (
        await session.execute(text(LOGIN_SQL), {"email": payload.email})
    ).first()
    if row is None:
        security.burn_password_check(payload.password)
        raise security.IdentityInvalid()
    if not security.verify_password(payload.password, row.password_hash):
        raise security.IdentityInvalid()
    if not row.is_active:
        raise security.IdentityInvalid()
    return TokenResponse(token=security.create_access_token(row.id))


@router.get("/me", response_model=ProfileResponse)
@profile_router.get("/profile", response_model=ProfileResponse)
async def read_me(account: security.CurrentAccount) -> ProfileResponse:
    """The caller's own profile, read fresh from the database on every request."""
    return _profile_response(account)


@router.patch("/me", response_model=ProfileResponse)
@profile_router.patch("/profile", response_model=ProfileResponse)
async def update_me(
    payload: ProfileUpdateRequest,
    account: security.CurrentAccount,
    session: SessionDep,
) -> ProfileResponse:
    """Edit the caller's profile.

    Why read back through security.load_account: guardrails read the stored row on
    the next request, so the answer here must be that row and not an echo of input.
    """
    values: dict[str, Any] = {
        name: getattr(payload, name)
        for name in payload.model_fields_set
        if name in UPDATABLE_COLUMNS
    }

    if "city" in values:
        # Store what was asked for and let coordinates follow the resolution, so a
        # typo keeps its name and a later catalog query still resolves the same way.
        resolution = await restaurants.resolve_city(session, values["city"])
        values["city"] = resolution.requested
        if "lat" not in values:
            values["lat"] = resolution.lat
            values["lng"] = resolution.lng

    if values:
        assignments = ", ".join(
            "allergens = CAST(:allergens AS text[])" if column == "allergens"
            else f"{column} = :{column}"
            for column in sorted(values)
        )
        await session.execute(
            text(
                f"UPDATE user_profiles SET {assignments}, updated_at = now() "
                "WHERE user_id = :user_id"
            ),
            {**values, "user_id": account.user_id},
        )

    updated = await security.load_account(session, account.user_id)
    return _profile_response(updated)
