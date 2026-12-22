"""REST surface for the catalogue and, since phase 2, the authenticated writes.

Why thin routes: every rule already lives in app.commerce and app.guardrails, so
these handlers only resolve identity from the bearer token and hand the service
the value it needs, which keeps REST and the MCP tools on one code path.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce import carts, confirmations, orders, restaurants
from app.commerce.schemas import (
    CATALOG_LIMIT_DEFAULT,
    CATALOG_LIMIT_MAX,
    AddItemRequest,
    CancelOrderRequest,
    CartView,
    CitiesResponse,
    ConfirmationView,
    DishQuery,
    DishSearchResponse,
    MenuResponse,
    OrderView,
    PlaceOrderRequest,
    RestaurantHit,
    RestaurantQuery,
    RestaurantSearchResponse,
    SetQuantityRequest,
)
from app.core import security
from app.core.db import get_session
from app.core.errors import AppError, validation_details

ORDER_LIMIT_DEFAULT = 20
ORDER_LIMIT_MAX = 50

router = APIRouter(prefix="/api", tags=["catalog"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]


def _catalog_query(
    city: str | None = None,
    cuisine: str | None = None,
    diet: str | None = None,
    veg: bool = False,
    max_price: Annotated[int | None, Query(ge=1)] = None,
    min_rating: Annotated[float | None, Query(ge=0, le=5)] = None,
    eta_max: Annotated[int | None, Query(ge=1)] = None,
    q: str | None = None,
    restaurant_id: str | None = None,
    open_only: bool = True,
    sort: str = "relevance",
    limit: Annotated[int, Query(ge=1, le=CATALOG_LIMIT_MAX)] = CATALOG_LIMIT_DEFAULT,
    offset: Annotated[int, Query(ge=0)] = 0,
    lat: Annotated[float | None, Query(ge=-90, le=90)] = None,
    lng: Annotated[float | None, Query(ge=-180, le=180)] = None,
    exclude_allergens: Annotated[list[str] | None, Query()] = None,
) -> RestaurantQuery:
    """Translate the public query names into the validated filter model.

    Why the translation: a validation failure raised inside a dependency would
    otherwise escape as an unhandled error, so it is re-raised as the canonical 422.
    """
    try:
        return RestaurantQuery(
            city=city,
            cuisine=cuisine,
            diet=diet,
            veg=veg,
            restaurant_id=restaurant_id,
            max_price_inr=max_price,
            min_rating=min_rating,
            eta_max_minutes=eta_max,
            q=q,
            open_only=open_only,
            sort=sort,
            limit=limit,
            offset=offset,
            lat=lat,
            lng=lng,
            exclude_allergens=list(exclude_allergens or []),
        )
    except ValidationError as exc:
        raise AppError(
            "validation_error",
            "the request did not match the expected schema",
            details=validation_details(exc),
        ) from exc


CatalogQueryDep = Annotated[RestaurantQuery, Depends(_catalog_query)]


@router.get("/cities", response_model=CitiesResponse)
async def get_cities(session: SessionDep) -> CitiesResponse:
    """Cities with their centre coordinates, the default delivery point for ETA."""
    return CitiesResponse(cities=await restaurants.list_cities(session))


@router.get("/restaurants", response_model=RestaurantSearchResponse)
async def search_restaurants(
    session: SessionDep, query: CatalogQueryDep
) -> RestaurantSearchResponse:
    """Restaurant search where each hit reports its fastest matching dish ETA."""
    return await restaurants.search_restaurants(session, query=query)


@router.get("/restaurants/{restaurant_id}", response_model=RestaurantHit)
async def get_restaurant(
    restaurant_id: str, session: SessionDep, query: CatalogQueryDep
) -> RestaurantHit:
    """One restaurant; a closed one is still readable, with orderable false."""
    return await restaurants.get_restaurant(
        session, restaurant_id=restaurant_id, query=query
    )


@router.get("/restaurants/{restaurant_id}/menu", response_model=MenuResponse)
async def get_menu(
    restaurant_id: str, session: SessionDep, query: CatalogQueryDep
) -> MenuResponse:
    """The full menu; reading a closed restaurant's menu is allowed by design."""
    return await restaurants.get_menu(session, restaurant_id=restaurant_id, query=query)


@router.get("/dishes", response_model=DishSearchResponse)
async def search_dishes(session: SessionDep, query: CatalogQueryDep) -> DishSearchResponse:
    """Dish level search, each dish carrying its own ETA and diet markers."""
    dish_query = DishQuery(**query.model_dump())
    return await restaurants.search_dishes(session, query=dish_query)


@router.get("/cart", response_model=CartView)
async def view_cart(session: SessionDep, user: security.CurrentUser) -> CartView:
    """The caller's active cart; an empty cart is a normal answer, never an error."""
    return await carts.get_cart(session, user=user)


@router.post("/cart/items", response_model=CartView)
async def add_cart_item(
    payload: AddItemRequest, session: SessionDep, user: security.CurrentUser
) -> CartView:
    """Add or set a line; guardrail refusals travel back as the canonical envelope."""
    return await carts.add_item(
        session,
        user=user,
        dish_id=payload.dish_id,
        quantity=payload.quantity,
        set_quantity=payload.set_quantity,
        replace_cart=payload.replace_cart,
    )


@router.patch("/cart/items/{dish_id}", response_model=CartView)
async def set_cart_item_quantity(
    dish_id: str,
    payload: SetQuantityRequest,
    session: SessionDep,
    user: security.CurrentUser,
) -> CartView:
    """Set one line's quantity, where 0 removes it, which keeps editing on one route."""
    return await carts.set_cart_item_quantity(
        session, user=user, dish_id=dish_id, quantity=payload.quantity
    )


@router.delete("/cart/items/{dish_id}", response_model=CartView)
async def delete_cart_item(
    dish_id: str, session: SessionDep, user: security.CurrentUser
) -> CartView:
    """Remove one line; removing an absent line is a no-op so clients can retry."""
    return await carts.remove_item(session, user=user, dish_id=dish_id)


@router.delete("/cart", response_model=CartView)
async def delete_cart(session: SessionDep, user: security.CurrentUser) -> CartView:
    """Empty the cart and drop its restaurant binding so any restaurant may follow."""
    return await carts.clear_cart(session, user=user)


@router.post("/orders/preview", response_model=ConfirmationView)
async def preview_order(
    session: SessionDep, user: security.CurrentUser
) -> ConfirmationView:
    """Price the cart and mint the single use confirmation id place_order requires."""
    return await confirmations.preview_order(session, user=user)


@router.post("/orders", response_model=OrderView, status_code=201)
async def place_order(
    session: SessionDep,
    user: security.CurrentUser,
    payload: PlaceOrderRequest | None = None,
) -> OrderView:
    """Place the order behind a valid confirmation id; the service enforces the gate.

    The body is optional on purpose: a missing id must answer confirmation_required
    from the confirmation service, not a schema error from the request layer.
    """
    confirmation_id = payload.confirmation_id if payload is not None else None
    return await orders.place_order(
        session, user=user, confirmation_id=confirmation_id or ""
    )


@router.get("/orders", response_model=list[OrderView])
async def list_orders(
    session: SessionDep,
    user: security.CurrentUser,
    limit: Annotated[int, Query(ge=1, le=ORDER_LIMIT_MAX)] = ORDER_LIMIT_DEFAULT,
) -> list[OrderView]:
    """The caller's recent orders, newest first, for history and preference memory."""
    return await orders.list_orders(session, user=user, limit=limit)


@router.get("/orders/{order_id}", response_model=OrderView)
async def track_order(
    order_id: str, session: SessionDep, user: security.CurrentUser
) -> OrderView:
    """Computed status for one of the caller's orders; a foreign id is a 404."""
    return await orders.track_order(session, user=user, order_id=order_id)


@router.post("/orders/{order_id}/cancel", response_model=OrderView)
async def cancel_order(
    order_id: str,
    session: SessionDep,
    user: security.CurrentUser,
    payload: CancelOrderRequest | None = None,
) -> OrderView:
    """Cancel while the simulator has not dispatched the order yet."""
    reason = payload.reason if payload is not None else None
    return await orders.cancel_order(session, user=user, order_id=order_id, reason=reason)
