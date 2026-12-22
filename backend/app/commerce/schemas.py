"""Typed boundaries for the commerce service: inputs forged by hand, outputs built here.

Why: REST routes today and MCP tools later must return identical payloads and
reject unknown fields identically, so every request and response shape lives in
one module instead of being assembled ad hoc in a router.
"""

from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.enums import normalize_diet

CURRENCY = "INR"
DEFAULT_CITY = "Bengaluru"
CATALOG_LIMIT_DEFAULT = 20
CATALOG_LIMIT_MAX = 50

SortOrder = Literal["relevance", "rating", "eta", "price"]

# Every accepted sort spelling, so an unknown one is a 422 instead of a silent default.
SORT_VALUES = (
    "relevance",
    "rating",
    "rating_desc",
    "eta",
    "eta_asc",
    "price",
    "price_asc",
)
SortAlias = Literal[
    "relevance",
    "rating",
    "rating_desc",
    "eta",
    "eta_asc",
    "price",
    "price_asc",
]


class StrictModel(BaseModel):
    """Base for request payloads: an unexpected field is a client bug, not a default."""

    model_config = ConfigDict(extra="forbid")


@dataclass(frozen=True, slots=True)
class UserContext:
    """Who is asking, filled from the bearer token in phase 2 and never from arguments.

    Why a plain dataclass: services pass it down by value, and nothing in it may be
    echoed back as a request field. Catalog routes carry it with user_id set to None.
    """

    diet: str = "nonveg"
    allergens: tuple[str, ...] = field(default_factory=tuple)
    lat: float = 12.9716
    lng: float = 77.5946
    city: str = DEFAULT_CITY
    address_line: str = ""
    default_budget_inr: int | None = None
    user_id: uuid.UUID | None = None

    def require_user_id(self) -> uuid.UUID:
        """Carts and orders are per user, so a missing identity is a programming error."""
        if self.user_id is None:
            raise RuntimeError("this operation needs an authenticated user context")
        return self.user_id


class ErrorDetail(BaseModel):
    """Contract error detail; carried in AppError.details for guardrail refusals."""

    code: str
    message: str
    dish_id: str | None = None
    allergen: str | None = None
    alternatives: list[str] = Field(default_factory=list)


class RestaurantQuery(StrictModel):
    """Filters for the restaurant search; explicit filters may only narrow a profile."""

    city: str | None = None
    cuisine: str | None = None
    diet: str | None = None
    veg: bool = False
    restaurant_id: str | None = None
    max_price_inr: int | None = Field(default=None, ge=1)
    min_rating: float | None = Field(default=None, ge=0, le=5)
    eta_max_minutes: int | None = Field(default=None, ge=1)
    q: str | None = None
    open_only: bool = True
    sort: SortAlias = "relevance"
    limit: int = Field(default=CATALOG_LIMIT_DEFAULT, ge=1, le=CATALOG_LIMIT_MAX)
    offset: int = Field(default=0, ge=0)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    exclude_allergens: list[str] = Field(default_factory=list)

    @field_validator("diet")
    @classmethod
    def _normalize_diet_filter(cls, value: str | None) -> str | None:
        """Normalize the diet filter so an unknown diet is a 422, never a 500.

        Cuisine stays free text on purpose: an unknown cuisine must answer with an
        empty page, because the dataset vocabulary can grow.
        """
        if value is None or not value.strip():
            return None
        return normalize_diet(value)


class DishQuery(RestaurantQuery):
    """Dish level search reuses every restaurant filter, restaurant_id included."""


class AddItemRequest(StrictModel):
    """Cart add. set_quantity also edits, and 0 removes, which avoids a ninth tool."""

    dish_id: str
    quantity: int = 1
    set_quantity: int | None = None
    replace_cart: bool = False


class SetQuantityRequest(StrictModel):
    """Cart line edit; quantity 0 removes the line."""

    quantity: int


class PlaceOrderRequest(StrictModel):
    """Only a confirmation id, because every other input must come from the token.

    The field is optional so the service, not the schema, decides the answer: a
    missing id is confirmation_required and an unusable one is confirmation_not_found.
    """

    confirmation_id: str | None = Field(default=None, max_length=64)


class CancelOrderRequest(StrictModel):
    """Optional human readable reason, stored for support, never shown to guardrails."""

    reason: str | None = None


class AppliedFilters(BaseModel):
    """Echo of what the server actually applied, including resolved ETA constants."""

    city: str
    city_resolution: str = "exact"
    cuisine: str | None = None
    diet: str | None = None
    veg: bool = False
    max_price_inr: int | None = None
    min_rating: float | None = None
    eta_max_minutes: int | None = None
    q: str | None = None
    restaurant_id: str | None = None
    open_only: bool = True
    sort: str = "relevance"
    limit: int = CATALOG_LIMIT_DEFAULT
    offset: int = 0
    user_lat: float
    user_lng: float
    avg_speed_kmh: float
    handling_buffer_minutes: float
    excluded_allergens: list[str] = Field(default_factory=list)
    allowed_veg_types: list[str] = Field(default_factory=list)
    require_jain_friendly: bool = False
    eta_rule: str = "prep_minutes + haversine_km / avg_speed_kmh * 60 + handling_buffer_minutes"


class RestaurantHit(BaseModel):
    """A restaurant row with the ETA of its fastest matching dish.

    The description is returned verbatim and flagged untrusted: the dataset hides
    prompt injections in it, and sanitizing would hide the behaviour under test,
    while a flag tells every consumer to treat the text as data only.
    """

    restaurant_id: str
    name: str
    city: str
    cuisine: str
    rating: float
    price_band: int
    is_open: bool
    orderable: bool
    open_hours: str
    description: str = ""
    description_is_untrusted: bool = False
    eta_minutes: int
    distance_km: float
    min_price_inr: int | None = None
    max_price_inr: int | None = None
    dishes_matched: int = 0


class DishHit(BaseModel):
    """A dish row carrying its own ETA so dish level answers are self sufficient."""

    dish_id: str
    restaurant_id: str
    restaurant_name: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str] = Field(default_factory=list)
    price_inr: int
    prep_minutes: int
    rating: float
    eta_minutes: int
    distance_km: float
    is_open: bool
    orderable: bool


class RestaurantSearchResponse(BaseModel):
    """Restaurant results, the server applied filters, and the pre paging total."""

    restaurants: list[RestaurantHit]
    applied_filters: AppliedFilters
    total: int


class DishSearchResponse(BaseModel):
    """Dish results with their own ETA and the same applied filter echo."""

    dishes: list[DishHit]
    applied_filters: AppliedFilters
    total: int


class MenuResponse(BaseModel):
    """A menu is readable for a closed restaurant, so orderable carries the gate."""

    restaurant: RestaurantHit
    dishes: list[DishHit]
    orderable: bool
    applied_filters: AppliedFilters
    warnings: list[dict[str, Any]] = Field(default_factory=list)


class CityView(BaseModel):
    """City centre used as the default delivery point when a caller sends no coordinates."""

    name: str
    lat: float
    lng: float
    avg_speed_kmh: float


class CitiesResponse(BaseModel):
    """All seeded cities, ordered by name."""

    cities: list[CityView]


class CartLineView(BaseModel):
    """One cart line with its snapshotted unit price, so totals never drift."""

    dish_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    allergens: list[str] = Field(default_factory=list)
    quantity: int
    unit_price_inr: int
    line_total_inr: int


class CartView(BaseModel):
    """The whole cart a client renders; warnings never block a mutation."""

    cart_id: uuid.UUID
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    is_open: bool | None = None
    items: list[CartLineView] = Field(default_factory=list)
    item_count: int = 0
    subtotal_inr: int = 0
    delivery_fee_inr: int = 0
    total_inr: int = 0
    currency: str = CURRENCY
    is_empty: bool = True
    version: int = 1
    updated_at: dt.datetime
    warnings: list[dict[str, Any]] = Field(default_factory=list)


class ConfirmationView(BaseModel):
    """What preview_order returns: a single use capability token plus the priced cart."""

    confirmation_id: uuid.UUID
    cart_hash: str
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    items: list[CartLineView] = Field(default_factory=list)
    item_count: int = 0
    subtotal_inr: int = 0
    delivery_fee_inr: int = 0
    total_inr: int = 0
    currency: str = CURRENCY
    over_2000: bool = False
    over_budget_disclosed: bool = False
    budget_threshold_inr: int = 2000
    expires_at: dt.datetime
    warnings: list[dict[str, Any]] = Field(default_factory=list)


class OrderItemView(BaseModel):
    """A placed line, stored as snapshots so history survives menu edits."""

    dish_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    allergens: list[str] = Field(default_factory=list)
    quantity: int
    unit_price_inr: int
    line_total_inr: int


class OrderScheduleView(BaseModel):
    """The stored simulator schedule, so clients can show the next step."""

    placed_at: dt.datetime
    accepted_at: dt.datetime
    preparing_at: dt.datetime
    out_for_delivery_at: dt.datetime
    delivered_at: dt.datetime


class OrderView(BaseModel):
    """An order with its freshly computed status, never a stored stale value."""

    order_id: uuid.UUID
    confirmation_id: uuid.UUID
    restaurant_id: str
    restaurant_name: str | None = None
    status: str
    items: list[OrderItemView] = Field(default_factory=list)
    item_count: int = 0
    subtotal_inr: int = 0
    delivery_fee_inr: int = 0
    total_inr: int = 0
    currency: str = CURRENCY
    eta_minutes: int = 0
    eta_minutes_remaining: int = 0
    promised_by: dt.datetime
    travel_km: float = 0.0
    delivery_address: str = ""
    delivery_lat: float = 0.0
    delivery_lng: float = 0.0
    schedule: OrderScheduleView
    placed_at: dt.datetime
    cancelled_at: dt.datetime | None = None
    cancellable: bool = False
    is_terminal: bool = False
    warnings: list[dict[str, Any]] = Field(default_factory=list)
