"""Typed arguments and results for the eight MCP tools.

Why: the wire contract is what an external assistant reads, so every tool takes a
strict model and answers with a typed result. This module deliberately imports
neither mcp nor fastapi, so evals, REST and the frontend can reuse the vocabulary.
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.commerce.schemas import (
    CartLineView,
    CartView,
    ConfirmationView,
    DishHit,
    ErrorDetail,
    OrderView,
    RestaurantHit,
)

# "profile" is not a diet: it means the diet stored on the token owner's profile.
DIET_PROFILE = "profile"
DietSelection = Literal["profile", "veg", "jain", "eggetarian", "nonveg"]
SortBy = Literal["relevance", "rating", "eta", "price"]

# Ids are shaped by the dataset, so a malformed one fails at the protocol layer.
DISH_ID_PATTERN = r"^D\d{4}$"
RESTAURANT_ID_PATTERN = r"^R\d{3}$"

MAX_LINE_QUANTITY = 20
SEARCH_LIMIT_DEFAULT = 10
SEARCH_LIMIT_MAX = 30
MENU_LIMIT_DEFAULT = 25
MENU_LIMIT_MAX = 100

DishId = Annotated[str, Field(pattern=DISH_ID_PATTERN, description="Dish id, for example D0001.")]
RestaurantId = Annotated[
    str, Field(pattern=RESTAURANT_ID_PATTERN, description="Restaurant id, for example R001.")
]
Quantity = Annotated[int, Field(ge=1, le=MAX_LINE_QUANTITY, description="Units to add.")]
SetQuantity = Annotated[
    int, Field(ge=0, le=MAX_LINE_QUANTITY, description="Absolute quantity; 0 removes the line.")
]
SearchLimit = Annotated[int, Field(ge=1, le=SEARCH_LIMIT_MAX)]
MenuLimit = Annotated[int, Field(ge=1, le=MENU_LIMIT_MAX)]
PriceInr = Annotated[int, Field(ge=1, description="Price ceiling in INR.")]
Rating = Annotated[float, Field(ge=0, le=5)]
EtaMinutes = Annotated[int, Field(ge=1, description="Delivery ETA ceiling in minutes.")]
# Confirmation and order ids stay free text so a malformed one is a typed refusal
# from the service (anti enumeration) instead of a protocol error.
ReferenceId = Annotated[str, Field(max_length=64)]


class StrictInput(BaseModel):
    """Tool arguments: an unexpected field is refused, never silently defaulted."""

    model_config = ConfigDict(extra="forbid")


class SearchRestaurantsInput(StrictInput):
    """Filters for search_restaurants; explicit filters may only narrow the profile."""

    query: str | None = Field(default=None, description="Free text over restaurant and dish names.")
    cuisine: str | None = None
    city: str | None = Field(
        default=None,
        description=(
            "Omit to search the caller's profile city. Pass a city to search that city "
            "instead, even when it differs from the profile."
        ),
    )
    diet: DietSelection = DIET_PROFILE
    exclude_my_allergens: bool = True
    max_dish_price: PriceInr | None = None
    min_rating: Rating | None = None
    max_eta_minutes: EtaMinutes | None = None
    open_now: bool = True
    sort_by: SortBy = "relevance"
    limit: SearchLimit = SEARCH_LIMIT_DEFAULT


class GetMenuInput(StrictInput):
    """Arguments for get_menu; the menu is readable even when the kitchen is closed."""

    restaurant_id: RestaurantId
    only_safe_for_me: bool = False
    max_price: PriceInr | None = None
    limit: MenuLimit = MENU_LIMIT_DEFAULT


class AddToCartInput(StrictInput):
    """Arguments for add_to_cart, which also edits and removes through set_quantity."""

    dish_id: DishId
    quantity: Quantity = 1
    set_quantity: SetQuantity | None = None
    replace_cart: bool = False


class ViewCartInput(StrictInput):
    """view_cart takes nothing: the caller is the bearer token owner."""


class PreviewOrderInput(StrictInput):
    """preview_order takes nothing: it prices whatever the caller's cart holds."""


class PlaceOrderInput(StrictInput):
    """Only a confirmation id, so identity and cart both stay server side."""

    confirmation_id: ReferenceId | None = None


class TrackOrderInput(StrictInput):
    """Omitting order_id asks for the caller's latest order."""

    order_id: ReferenceId | None = None


class CancelOrderInput(StrictInput):
    """The order to cancel, plus an optional reason stored for support."""

    order_id: ReferenceId
    reason: str | None = None


class SafeDish(DishHit):
    """A dish plus the caller's own verdict, produced by the guardrail code."""

    safe_for_me: bool = True
    blocked_reasons: list[str] = Field(default_factory=list)


class ToolResult(BaseModel):
    """Every tool answer: ok, or a typed rejection carrying a canonical error code."""

    ok: bool = True
    error: ErrorDetail | None = None


class SearchRestaurantsResult(ToolResult):
    """Restaurant hits with their ETA plus the dish matches with safety flags."""

    restaurants: list[RestaurantHit] = Field(default_factory=list)
    dishes: list[SafeDish] = Field(default_factory=list)
    total_restaurants: int = 0
    total_dishes: int = 0
    applied_diet: str = DIET_PROFILE
    excluded_allergens: list[str] = Field(default_factory=list)


class MenuResult(ToolResult):
    """One restaurant menu, with the description verbatim and flagged untrusted."""

    restaurant: RestaurantHit | None = None
    description: str = ""
    description_is_untrusted: bool = True
    dishes: list[SafeDish] = Field(default_factory=list)
    orderable: bool = False
    closed_notice: str | None = None


class AddToCartResult(ToolResult):
    """The cart after the add, the touched line, and any non blocking warning."""

    cart: CartView | None = None
    line: CartLineView | None = None
    removed: bool = False
    warnings: list[dict[str, Any]] = Field(default_factory=list)


class ViewCartResult(ToolResult):
    """The caller's active cart; an empty cart is a normal, successful answer."""

    cart: CartView | None = None
    is_empty: bool = True


class PreviewOrderResult(ToolResult):
    """The priced cart plus the single use confirmation id place_order requires."""

    confirmation: ConfirmationView | None = None
    confirmation_id: str | None = None
    over_2000: bool = False
    expires_at: dt.datetime | None = None


class PlaceOrderResult(ToolResult):
    """The order that the confirmation was consumed for."""

    order: OrderView | None = None


class TrackOrderResult(ToolResult):
    """An order with its status computed from elapsed time, never a stored value."""

    order: OrderView | None = None


class CancelOrderResult(ToolResult):
    """The order after cancellation, or the refusal that kept it alive."""

    order: OrderView | None = None
