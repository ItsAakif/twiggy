"""Phase 1 catalog routes, the read-only surface the frontend and evals consume.

Why so little here: cart, confirmation and order routes arrive in phase 2 with
bearer auth, and they will call the same services this router calls, so the
routes stay thin and every rule lives in app.commerce or app.guardrails.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce import restaurants
from app.commerce.schemas import (
    CATALOG_LIMIT_DEFAULT,
    CATALOG_LIMIT_MAX,
    CitiesResponse,
    DishQuery,
    DishSearchResponse,
    MenuResponse,
    RestaurantHit,
    RestaurantQuery,
    RestaurantSearchResponse,
)
from app.core.db import get_session
from app.core.errors import AppError, validation_details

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
