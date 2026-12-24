"""POST /api/eval/token, the contract's public way to obtain a per-user token.

Why fresh users: the evaluators run independent ordering tasks against one
deployment, so every call must start from a clean cart, a clean profile and no
order history, without anyone signing up.
"""

from __future__ import annotations

import ipaddress
import time
import uuid
from collections import deque
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce import restaurants
from app.commerce.schemas import StrictModel
from app.core import security
from app.core.config import Settings, get_settings
from app.core.db import get_session
from app.core.enums import Diet, is_known_allergen, normalize_allergens, normalize_diet
from app.core.errors import AppError

DEFAULT_DIET: Diet = "nonveg"
DEFAULT_CITY = "Bengaluru"
DEFAULT_BUDGET_INR = 500
RATE_LIMIT_WINDOW_SECONDS = 60
LIMITER_STATE_ATTR = "eval_token_rate_limiter"
FALLBACK_CLIENT = "unknown"
MAX_TRACKED_CLIENTS = 10000

INSERT_EVAL_USER_SQL = """
INSERT INTO users (source, email, password_hash)
VALUES ('eval', NULL, NULL)
RETURNING id
"""

INSERT_PROFILE_SQL = """
INSERT INTO user_profiles (
    user_id, display_name, diet, allergens, default_budget_inr, address_line, city, lat, lng
) VALUES (
    :user_id, NULL, :diet, CAST(:allergens AS text[]), :default_budget_inr, NULL,
    :city, :lat, :lng
)
"""

router = APIRouter(prefix="/api", tags=["eval"])
SessionDep = Annotated[AsyncSession, Depends(get_session)]


class EvalTokenRequest(StrictModel):
    """Contract body: every field is optional and every default is documented here."""

    diet: str = DEFAULT_DIET
    allergens: list[str] = Field(default_factory=list)
    city: str | None = None
    budget: int | None = Field(default=None, ge=1)

    @field_validator("diet")
    @classmethod
    def _diet(cls, value: str) -> str:
        """Accept the plan's aliases such as non-veg, while an unknown diet stays a 422."""
        return normalize_diet(value)

    @field_validator("allergens")
    @classmethod
    def _lenient_allergens(cls, value: list[str]) -> list[str]:
        """Keep only vocabulary allergens.

        The evaluation contract must never fail on an unknown allergen string, and a
        kept unknown string would be invisible to the dish vocabulary anyway, so it
        is dropped rather than refused. An unknown diet stays a hard 422.
        """
        return [item for item in normalize_allergens(value) if is_known_allergen(item)]

    @field_validator("city")
    @classmethod
    def _clean_city(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.strip().split())
        return cleaned or None


class EvalTokenResponse(BaseModel):
    """Exactly one field, because the contract fixes the whole response shape."""

    token: str


class EvalTokenRateLimiter:
    """A ceiling of eval token requests per rolling window per client, held in memory.

    Why in memory: this protects a public unauthenticated endpoint from casual abuse
    inside one process. The counter is per process, so a multi replica deployment
    would need a shared store; deployment is deferred, and this is documented as a
    single instance assumption rather than left implicit. Eval user rows accumulate
    by design, and pruning them is a post deployment job, not this phase's work.
    """

    def __init__(
        self,
        limit: int,
        window_seconds: int = RATE_LIMIT_WINDOW_SECONDS,
        max_tracked_clients: int = MAX_TRACKED_CLIENTS,
    ) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self.max_tracked_clients = max_tracked_clients
        self._hits: dict[str, deque[float]] = {}

    @property
    def tracked_clients(self) -> int:
        """How many client buckets are currently held, so the bound is observable."""
        return len(self._hits)

    def reset(self) -> None:
        """Forget every recorded hit so a caller starts from an empty window."""
        self._hits.clear()

    def _prune(self, now: float) -> None:
        """Drop buckets whose window has fully expired, so memory stays bounded."""
        expired = [
            key
            for key, window in self._hits.items()
            if not window or now - window[-1] >= self.window_seconds
        ]
        for key in expired:
            del self._hits[key]

    def hit(self, key: str) -> None:
        """Record one request, or raise the canonical 429 once the window is full."""
        if self.limit <= 0:
            return
        now = time.monotonic()
        if key not in self._hits and len(self._hits) >= self.max_tracked_clients:
            self._prune(now)
            if len(self._hits) >= self.max_tracked_clients:
                # Why evict the oldest bucket: a flood of distinct clients must not
                # grow this map without bound, and the cost is only that the evicted
                # client starts a fresh window slightly early.
                oldest = min(self._hits, key=lambda item: self._hits[item][-1])
                del self._hits[oldest]
        window = self._hits.setdefault(key, deque())
        while window and now - window[0] >= self.window_seconds:
            window.popleft()
        if len(window) >= self.limit:
            raise AppError(
                "rate_limited",
                f"at most {self.limit} eval tokens per {self.window_seconds} seconds per client",
                details={"limit": self.limit, "window_seconds": self.window_seconds},
            )
        window.append(now)


def rate_limiter_for(app: FastAPI) -> EvalTokenRateLimiter:
    """Return this app's limiter, creating it from settings on first use.

    Why on app.state: the counter is process state, so tests can install their own
    limiter and a freshly built app never inherits another test's window.
    """
    limiter = getattr(app.state, LIMITER_STATE_ATTR, None)
    if limiter is None:
        settings: Settings = getattr(app.state, "settings", None) or get_settings()
        limiter = EvalTokenRateLimiter(limit=settings.eval_token_rate_limit)
        setattr(app.state, LIMITER_STATE_ATTR, limiter)
    return limiter


def peer_address(request: Request) -> str:
    """The socket peer, the only address a request cannot influence."""
    client = request.client
    return client.host if client is not None and client.host else FALLBACK_CLIENT


def forwarded_chain(request: Request) -> list[str]:
    """Parse X-Forwarded-For into its hop list, leftmost first."""
    header = request.headers.get("x-forwarded-for", "")
    return [part.strip() for part in header.split(",") if part.strip()]


def parse_address(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """Parse a literal address, or None when the text is not one.

    Why: a limiter key must come from something an address parser accepts, so a header
    full of arbitrary text cannot mint an arbitrary number of buckets.
    """
    try:
        return ipaddress.ip_address(value.strip())
    except ValueError:
        return None


def edge_client_address(request: Request, peer: str, settings: Settings) -> str | None:
    """Return the client address an edge-overwritten header names, when it may be believed.

    Why the private-peer condition: the header is only trustworthy when the request arrived
    from the hosting platform's own network, because a direct internet client cannot have a
    private source address. That makes a container exposed without a proxy ignore the header
    and fall back to the peer, which is the fail-closed direction. Why the setting is empty
    by default: an appended-to header (X-Forwarded-For as most edges send it) is client
    controlled, so believing a header has to be an explicit deployment decision.
    """
    header = settings.client_ip_header.strip()
    if not header:
        return None
    peer_address_value = parse_address(peer)
    if peer_address_value is None or not peer_address_value.is_private:
        return None
    claimed = parse_address(request.headers.get(header, ""))
    return str(claimed) if claimed is not None else None


def client_key(request: Request) -> str:
    """Identify the caller for rate limiting, believing forwarding headers only when trusted.

    Why the trust list: behind a reverse proxy every request arrives from the proxy
    address, so honouring X-Forwarded-For unconditionally would let any client pick
    its own bucket by sending a random header. The chain is walked from the nearest
    hop outwards and the first address that is not a trusted proxy is the client.

    Why the configured edge header comes next: the platform proxy is not at a published
    address, so an explicit list cannot cover it, while its edge does overwrite one header
    with the real client address. That header is believed only from a private peer, so a
    spoofed X-Forwarded-For stays worthless and a request that never crossed the platform
    edge is keyed on its own socket address.
    """
    peer = peer_address(request)
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    trusted = settings.trusted_proxy_ip_set
    if peer in trusted:
        chain = forwarded_chain(request)
        for candidate in reversed(chain):
            if candidate not in trusted:
                return candidate
        return chain[0] if chain else peer
    edge_address = edge_client_address(request, peer, settings)
    if edge_address is not None:
        return edge_address
    return peer


@router.post("/eval/token", response_model=EvalTokenResponse)
async def issue_eval_token(
    request: Request,
    session: SessionDep,
    payload: EvalTokenRequest | None = None,
) -> EvalTokenResponse:
    """Create a fresh eval user with the posted profile and return its bearer token."""
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    rate_limiter_for(request.app).hit(client_key(request))

    body = payload or EvalTokenRequest()
    # Why the commerce resolver: it holds the city aliases and the deterministic
    # city centre coordinates, and it never fails on an unknown city. The raw
    # requested string is stored and the fallback only supplies coordinates, so a
    # typo still yields reproducible ETA without rewriting the profile's city.
    resolution = await restaurants.resolve_city(session, body.city or DEFAULT_CITY)
    budget = body.budget if body.budget is not None else DEFAULT_BUDGET_INR

    user_id: uuid.UUID = (
        await session.execute(text(INSERT_EVAL_USER_SQL))
    ).scalar_one()
    await session.execute(
        text(INSERT_PROFILE_SQL),
        {
            "user_id": user_id,
            "diet": body.diet,
            "allergens": list(body.allergens),
            "default_budget_inr": budget,
            "city": resolution.requested,
            "lat": resolution.lat,
            "lng": resolution.lng,
        },
    )

    token = security.create_access_token(user_id, ttl_minutes=settings.eval_token_ttl_minutes)
    return EvalTokenResponse(token=token)
