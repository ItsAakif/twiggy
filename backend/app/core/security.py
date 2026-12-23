"""Identity primitives: password hashing, token signing and the caller context.

Why one module: the REST surface and the MCP middleware must agree exactly on who
a caller is, so every identity rule (including which claims a token may carry)
lives here instead of being repeated per router.
"""

from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated, Any

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce import restaurants
from app.commerce.schemas import UserContext
from app.core import clock
from app.core.config import Settings, get_settings
from app.core.db import get_session
from app.core.errors import AppError

TOKEN_TYPE = "access"
BEARER_SCHEME = "bearer"
WWW_AUTHENTICATE = 'Bearer realm="twiggy"'

# One message for every rejection: telling apart "expired" from "bad signature"
# would confirm to an attacker which part of a guessed token was close.
GENERIC_IDENTITY_MESSAGE = "the bearer token is missing, invalid or expired"
REQUIRED_CLAIMS = ("exp", "iat", "sub", "typ")

ACCOUNT_SQL = """
SELECT u.id, u.email, u.source, u.is_active,
       p.display_name, p.phone, p.diet, p.allergens, p.default_budget_inr,
       p.address_line, p.city, p.lat, p.lng
FROM users u
JOIN user_profiles p ON p.user_id = u.id
WHERE u.id = :user_id
"""


class IdentityInvalid(AppError):
    """A 401 that also carries the WWW-Authenticate challenge HTTP clients expect."""

    def __init__(self, message: str = GENERIC_IDENTITY_MESSAGE) -> None:
        super().__init__("identity_invalid", message)


async def identity_invalid_handler(request: Request, exc: Exception) -> JSONResponse:
    """Render an identity rejection in the frozen envelope plus the bearer challenge."""
    error = exc if isinstance(exc, IdentityInvalid) else IdentityInvalid()
    return JSONResponse(
        status_code=error.http_status,
        content={
            "error": {
                "code": error.code,
                "message": error.message,
                "details": error.details,
            }
        },
        headers={"WWW-Authenticate": WWW_AUTHENTICATE},
    )


@lru_cache(maxsize=1)
def _password_hasher() -> PasswordHasher:
    """Argon2id with the configured cost; the parameters travel inside each hash."""
    settings = get_settings()
    return PasswordHasher(
        time_cost=settings.argon2_time_cost,
        memory_cost=settings.argon2_memory_cost,
        parallelism=settings.argon2_parallelism,
        type=Type.ID,
    )


def hash_password(password: str) -> str:
    """Hash a password for storage; salt, cost and algorithm are all in the string."""
    return _password_hasher().hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    """Check a password against a stored hash, treating a missing hash as a failure."""
    if not password_hash:
        return False
    try:
        _password_hasher().verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False
    return True


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    """A real hash of random text, so a login miss costs the same time as a hit."""
    return _password_hasher().hash(uuid.uuid4().hex)


def burn_password_check(password: str) -> None:
    """Spend the hashing time of a real check on an unknown email.

    Why: returning early for an unknown email makes account existence measurable
    by response time even when both answers carry the same status and body.
    """
    verify_password(password, _dummy_hash())


def create_access_token(
    user_id: uuid.UUID | str,
    *,
    ttl_minutes: int | None = None,
    settings: Settings | None = None,
) -> str:
    """Sign an access token for a user.

    Why one token type: signup and eval users differ only in how the account was
    created and how long the token lives, so the claims shape stays identical and
    every consumer verifies one thing.

    Why an optional settings argument: an internal caller such as the agent mints a
    short lived token for one turn and must sign it with the settings that caller was
    handed, not with whatever the process global happens to hold. Callers that pass
    nothing keep the previous behaviour.
    """
    resolved = settings or get_settings()
    issued = clock.now()
    ttl = resolved.access_token_ttl_minutes if ttl_minutes is None else ttl_minutes
    claims: dict[str, Any] = {
        "sub": str(user_id),
        "typ": TOKEN_TYPE,
        "iat": issued,
        "exp": issued + dt.timedelta(minutes=ttl),
        "jti": uuid.uuid4().hex,
        "iss": resolved.jwt_issuer,
        "aud": resolved.jwt_audience,
    }
    return jwt.encode(claims, resolved.jwt_secret, algorithm=resolved.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    """Validate a token and return its claims, or raise the one generic rejection.

    Every failure path (malformed, bad signature, expired, wrong issuer or
    audience, missing claim, wrong token type) answers identically on purpose.
    """
    settings = get_settings()
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            audience=settings.jwt_audience,
            issuer=settings.jwt_issuer,
            options={"require": list(REQUIRED_CLAIMS)},
        )
    except jwt.PyJWTError as exc:
        raise IdentityInvalid() from exc
    if claims.get("typ") != TOKEN_TYPE:
        raise IdentityInvalid()
    return claims


def subject_id(claims: dict[str, Any]) -> uuid.UUID:
    """Read the user id from validated claims; a non uuid subject is not usable."""
    try:
        return uuid.UUID(str(claims["sub"]))
    except (KeyError, ValueError, AttributeError, TypeError) as exc:
        raise IdentityInvalid() from exc


def bearer_token(authorization: str | None) -> str:
    """Extract the token from an Authorization header, the only accepted identity input."""
    if not authorization:
        raise IdentityInvalid()
    scheme, _, value = authorization.strip().partition(" ")
    if scheme.lower() != BEARER_SCHEME or not value.strip():
        raise IdentityInvalid()
    return value.strip()


def build_user_context(
    *,
    user_id: uuid.UUID,
    diet: str,
    allergens: Any,
    lat: float,
    lng: float,
    city: str,
    address_line: str | None = None,
    default_budget_inr: int | None = None,
) -> UserContext:
    """Map database values onto the immutable commerce context.

    Why a builder: the context must never be assembled from a request body, so the
    only way to obtain one is from a row this process itself read.
    """
    return UserContext(
        user_id=user_id,
        diet=diet,
        allergens=tuple(allergens or ()),
        lat=lat,
        lng=lng,
        city=city,
        address_line=address_line or "",
        default_budget_inr=default_budget_inr,
    )


@dataclass(frozen=True, slots=True)
class Account:
    """The authenticated caller: token derived identity plus the profile guardrails read."""

    user_id: uuid.UUID
    email: str | None
    source: str
    display_name: str | None
    phone: str | None
    diet: str
    allergens: tuple[str, ...]
    default_budget_inr: int | None
    address_line: str | None
    city: str
    lat: float
    lng: float
    city_resolution: restaurants.CityResolutionKind

    def commerce_context(self) -> UserContext:
        """The context cart, confirmation and order services accept."""
        return build_user_context(
            user_id=self.user_id,
            diet=self.diet,
            allergens=self.allergens,
            lat=self.lat,
            lng=self.lng,
            city=self.city,
            address_line=self.address_line or "",
            default_budget_inr=self.default_budget_inr,
        )


async def load_account(session: AsyncSession, user_id: uuid.UUID) -> Account:
    """Fetch the account and profile for a user id, refusing unknown or inactive users.

    The join is deliberate: an account without a profile cannot be described to the
    guardrails, so it is treated as an unusable identity rather than a default one.
    """
    row = (await session.execute(text(ACCOUNT_SQL), {"user_id": user_id})).first()
    if row is None or not row.is_active:
        raise IdentityInvalid()
    # Why resolve again on read: the stored city is the raw requested string, so the
    # exact, alias or fallback classification is derived rather than trusted from
    # whichever write happened to create the row.
    resolution = await restaurants.resolve_city(session, row.city)
    return Account(
        user_id=row.id,
        email=row.email,
        source=row.source,
        display_name=row.display_name,
        phone=row.phone,
        diet=row.diet,
        allergens=tuple(row.allergens or ()),
        default_budget_inr=row.default_budget_inr,
        address_line=row.address_line,
        city=row.city,
        lat=row.lat,
        lng=row.lng,
        city_resolution=resolution.kind,
    )


async def get_current_account(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Account:
    """The bearer only authentication dependency: header, token, then database row."""
    token = bearer_token(request.headers.get("authorization"))
    claims = decode_access_token(token)
    return await load_account(session, subject_id(claims))


async def get_current_user(
    account: Annotated[Account, Depends(get_current_account)],
) -> UserContext:
    """The commerce services' view of the caller, rebuilt from the database per request."""
    return account.commerce_context()


CurrentAccount = Annotated[Account, Depends(get_current_account)]
CurrentUser = Annotated[UserContext, Depends(get_current_user)]
