"""Catalogue reads: cities, restaurant search, menus and dish search.

Why this module exists: the same service calls back the REST catalog routes now
and the MCP search_restaurants tool later, so filters, ETA and the applied filter
echo are implemented once. Filtering and ETA ordering run in SQL through
twiggy_eta_minutes so the database and the Python ETA cannot diverge.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce.eta import (
    dish_eta_minutes,
    eta_constants,
    eta_params,
    eta_sql,
    haversine_km,
)
from app.commerce.schemas import (
    AppliedFilters,
    CityView,
    DishHit,
    DishQuery,
    DishSearchResponse,
    MenuResponse,
    RestaurantHit,
    RestaurantQuery,
    RestaurantSearchResponse,
    UserContext,
)
from app.core.errors import AppError
from app.guardrails.allergens import exclusion_sql, normalized_allergen_set
from app.guardrails.availability import restaurant_orderable, restaurant_warnings
from app.guardrails.diet import DietScope, combine_scopes, diet_scope, scope_sql, veg_only_scope

CITY_ALIASES: dict[str, str] = {
    "bangalore": "bengaluru",
    "bombay": "mumbai",
    "madras": "chennai",
    "new delhi": "delhi",
}

SORT_ALIASES: dict[str, str] = {
    "relevance": "relevance",
    "rating": "rating",
    "rating_desc": "rating",
    "eta": "eta",
    "eta_asc": "eta",
    "price": "price",
    "price_asc": "price",
}

RESTAURANT_ORDER: dict[str, str] = {
    "relevance": "r.is_open DESC, g.dishes_matched DESC, r.rating DESC, g.eta_minutes ASC, g.restaurant_id",
    "rating": "r.rating DESC, g.eta_minutes ASC, g.restaurant_id",
    "eta": "g.eta_minutes ASC, r.rating DESC, g.restaurant_id",
    "price": "r.price_band ASC, r.rating DESC, g.eta_minutes ASC, g.restaurant_id",
}

DISH_ORDER: dict[str, str] = {
    "relevance": "m.eta_minutes ASC, m.dish_rating DESC, m.dish_id ASC",
    "rating": "m.dish_rating DESC, m.eta_minutes ASC, m.dish_id ASC",
    "eta": "m.eta_minutes ASC, m.dish_id ASC",
    "price": "m.price_inr ASC, m.eta_minutes ASC, m.dish_id ASC",
}

DISTANCE_KM_SQL = (
    "haversine_km(r.lat, r.lng, CAST(:user_lat AS double precision), "
    "CAST(:user_lng AS double precision))"
)


@dataclass(frozen=True, slots=True)
class RestaurantRow:
    """The restaurant fields the commerce layer needs, never the description."""

    restaurant_id: str
    name: str
    city: str
    cuisine: str
    lat: float
    lng: float
    rating: float
    price_band: int
    is_open: bool
    open_hours: str
    description: str = ""


@dataclass(frozen=True, slots=True)
class CatalogContext:
    """Resolved location for one catalog request: which city, coordinates and filter."""

    city: str
    lat: float
    lng: float
    avg_speed_kmh: float
    handling_buffer_minutes: float
    # None means no city filter at all, which is the profile-only default.
    city_filter: str | None = None
    city_resolution: CityResolutionKind = "exact"


CityResolutionKind = Literal["exact", "alias", "fallback"]


@dataclass(frozen=True, slots=True)
class CityResolution:
    """How one requested city resolved, including the raw string a profile should store.

    Why the raw string: the plan stores what the caller asked for and resolves it
    again on every read, so saving a profile can never silently rewrite an address.
    """

    requested: str
    city: str
    lat: float
    lng: float
    kind: CityResolutionKind


def normalize_sort(sort: str | None) -> str:
    """Map a client sort name onto relevance, rating, eta or price; unknown falls back."""
    if not sort:
        return "relevance"
    return SORT_ALIASES.get(sort.strip().lower(), "relevance")


def _normalize_city_key(value: str) -> str:
    return " ".join(value.strip().lower().split())


def clean_city_input(requested: str | None) -> str:
    """Collapse whitespace without touching case, so the stored city reads as asked."""
    return " ".join(requested.split()) if requested else ""


def _default_city(cities: list[CityView]) -> CityView:
    """The documented fallback centre, Bengaluru, else the first seeded city."""
    for city in cities:
        if _normalize_city_key(city.name) == "bengaluru":
            return city
    return cities[0]


async def list_cities(session: AsyncSession) -> list[CityView]:
    """All seeded cities ordered by name, the source of the ETA default coordinates."""
    rows = (
        await session.execute(
            text("SELECT name, lat, lng, avg_speed_kmh FROM cities ORDER BY name")
        )
    ).all()
    return [
        CityView(name=row.name, lat=row.lat, lng=row.lng, avg_speed_kmh=row.avg_speed_kmh)
        for row in rows
    ]


async def resolve_city_centre(session: AsyncSession, requested: str | None) -> CityView:
    """Match a city name (or a known alias) to its centre, defaulting to Bengaluru.

    Why never fail: an unknown city must return an empty result set, not a 500, so
    the coordinates fall back to a documented centre. It shares one implementation
    with resolve_city so the centre and the catalog filter can never disagree.
    """
    resolution = await resolve_city(session, requested)
    cities = await list_cities(session)
    if not cities:
        raise AppError("cities_unavailable", "the cities table is empty")
    target = _normalize_city_key(resolution.city)
    for city in cities:
        if _normalize_city_key(city.name) == target:
            return city
    return _default_city(cities)


async def resolve_city(session: AsyncSession, requested: str | None) -> CityResolution:
    """Resolve a requested city as exact match, then alias, then the default centre.

    Why this shape: profiles store the raw requested string and report how it
    resolved, so an unknown city still gets working coordinates without its name
    being overwritten, and a catalog query for that user resolves the same way.
    """
    cities = await list_cities(session)
    if not cities:
        raise AppError("cities_unavailable", "the cities table is empty")
    default = _default_city(cities)
    raw = clean_city_input(requested)
    if raw:
        key = _normalize_city_key(raw)
        for city in cities:
            if _normalize_city_key(city.name) == key:
                return CityResolution(
                    requested=raw, city=city.name, lat=city.lat, lng=city.lng, kind="exact"
                )
        target = CITY_ALIASES.get(key)
        if target is not None:
            for city in cities:
                if _normalize_city_key(city.name) == target:
                    return CityResolution(
                        requested=raw, city=city.name, lat=city.lat, lng=city.lng, kind="alias"
                    )
        return CityResolution(
            requested=raw,
            city=default.name,
            lat=default.lat,
            lng=default.lng,
            kind="fallback",
        )
    # No city was requested, so the stored value is the default name itself and
    # every later read resolves it as an exact match.
    return CityResolution(
        requested=default.name,
        city=default.name,
        lat=default.lat,
        lng=default.lng,
        kind="exact",
    )


async def resolve_catalog_context(
    session: AsyncSession,
    *,
    query: RestaurantQuery,
    user: UserContext | None = None,
) -> CatalogContext:
    """Decide the coordinates used for ETA and the city the SQL filters on.

    Why resolve the filter: the alias map is the only place that knows bangalore is
    Bengaluru, so filtering on the raw string made the filter and the applied filter
    echo disagree and silently returned nothing. An exact or alias city filters on
    the canonical name; an unknown one filters on what was asked, which honestly
    yields no rows instead of another city's restaurants. The profile city only
    supplies coordinates, so it does not narrow the result set on its own.
    """
    reported_city = query.city or (user.city if user is not None else None)
    resolution = await resolve_city(session, reported_city)
    speed, buffer = eta_constants()
    echo_city = (
        resolution.requested if resolution.kind == "fallback" else resolution.city
    )
    city_filter = None
    if query.city:
        city_filter = (
            resolution.requested if resolution.kind == "fallback" else resolution.city
        )
    if query.lat is not None and query.lng is not None:
        return CatalogContext(
            echo_city, query.lat, query.lng, speed, buffer, city_filter, resolution.kind
        )
    if user is not None and user.user_id is not None:
        return CatalogContext(
            echo_city, user.lat, user.lng, speed, buffer, city_filter, resolution.kind
        )
    return CatalogContext(
        echo_city, resolution.lat, resolution.lng, speed, buffer, city_filter, resolution.kind
    )


async def load_restaurant_row(session: AsyncSession, restaurant_id: str) -> RestaurantRow:
    """Fetch one restaurant or raise unknown_restaurant, used by menus and by ordering."""
    row = (
        await session.execute(
            text(
                "SELECT id, name, city, cuisine, lat, lng, rating, price_band, is_open, "
                "open_hours, description FROM restaurants WHERE id = :restaurant_id"
            ),
            {"restaurant_id": restaurant_id},
        )
    ).first()
    if row is None:
        raise AppError(
            "unknown_restaurant",
            f"no restaurant with id {restaurant_id}",
            details={"restaurant_id": restaurant_id},
        )
    return RestaurantRow(
        restaurant_id=row.id,
        name=row.name,
        city=row.city,
        cuisine=row.cuisine,
        lat=row.lat,
        lng=row.lng,
        rating=float(row.rating),
        price_band=row.price_band,
        is_open=row.is_open,
        open_hours=row.open_hours,
        description=row.description,
    )


def resolve_diet_scope(query: RestaurantQuery, user: UserContext | None) -> DietScope:
    """Intersect the profile diet with any explicit diet or veg filter.

    Documented rule: an explicit filter may only narrow the caller's profile, so a
    Jain profile asking for diet=nonveg still sees only Jain friendly dishes.
    """
    scopes: list[DietScope | None] = []
    try:
        if user is not None and user.diet:
            scopes.append(diet_scope(user.diet))
        if query.diet:
            scopes.append(diet_scope(query.diet))
        if query.veg:
            scopes.append(veg_only_scope())
        return combine_scopes(*scopes)
    except ValueError as exc:
        # Why translate: a filter is client input, so an unknown diet must be a 422
        # with the canonical code instead of an unhandled ValueError and a 500.
        raise AppError(
            "validation_error",
            "the diet filter must be one of veg, jain, eggetarian, nonveg",
            details={"field": "diet", "reason": str(exc)},
        ) from exc


def resolve_excluded_allergens(
    query: RestaurantQuery, user: UserContext | None
) -> list[str]:
    """Union the profile allergens with any explicit exclusion, never a reduction."""
    allergens = set(normalized_allergen_set(query.exclude_allergens))
    if user is not None:
        allergens |= normalized_allergen_set(user.allergens)
    return sorted(allergens)


def _scoped_sql(
    query: RestaurantQuery,
    context: CatalogContext,
    scope: DietScope,
    excluded_allergens: list[str],
) -> tuple[str, dict[str, Any]]:
    """Build the CTE that applies every filter and computes the SQL side ETA."""
    clauses = ["d.is_available = true"]
    params: dict[str, Any] = dict(eta_params(context.lat, context.lng))
    if query.open_only:
        clauses.append("r.is_open = true")
    if query.restaurant_id:
        clauses.append("r.id = :restaurant_id")
        params["restaurant_id"] = query.restaurant_id
    if context.city_filter:
        clauses.append("r.city ILIKE :city_filter")
        params["city_filter"] = context.city_filter
    if query.cuisine:
        clauses.append("r.cuisine ILIKE :cuisine_filter")
        params["cuisine_filter"] = query.cuisine.strip()
    if query.min_rating is not None:
        clauses.append("r.rating >= CAST(:min_rating AS numeric)")
        params["min_rating"] = query.min_rating
    if query.max_price_inr is not None:
        clauses.append("d.price_inr <= :max_price_inr")
        params["max_price_inr"] = query.max_price_inr
    if query.q:
        clauses.append("(r.name ILIKE :q_filter OR d.name ILIKE :q_filter)")
        params["q_filter"] = f"%{query.q.strip()}%"

    diet_clause, diet_params = scope_sql(scope, veg_type_column="d.veg_type")
    clauses.append(diet_clause)
    params.update(diet_params)

    allergen_clause, allergen_params = exclusion_sql(excluded_allergens, column="d.allergens")
    clauses.append(allergen_clause)
    params.update(allergen_params)

    eta_expression = eta_sql("d.prep_minutes", "r.lat", "r.lng")
    where = "\n      AND ".join(clauses)
    sql = f"""
WITH scoped AS (
    SELECT d.id AS dish_id, d.restaurant_id, d.name AS dish_name, d.veg_type,
           d.jain_friendly, d.allergens, d.price_inr, d.prep_minutes,
           d.spice_level, d.rating AS dish_rating,
           r.name AS restaurant_name, r.city, r.cuisine, r.rating AS restaurant_rating,
           r.price_band, r.is_open, r.open_hours,
           {DISTANCE_KM_SQL} AS distance_km,
           {eta_expression} AS eta_minutes
    FROM dishes d
    JOIN restaurants r ON r.id = d.restaurant_id
    WHERE {where}
),
matched AS (
    SELECT scoped.* FROM scoped
    WHERE (CAST(:eta_max_minutes AS integer) IS NULL
           OR scoped.eta_minutes <= CAST(:eta_max_minutes AS integer))
)
"""
    params["eta_max_minutes"] = query.eta_max_minutes
    return sql, params


def _applied_filters(
    query: RestaurantQuery,
    context: CatalogContext,
    scope: DietScope,
    excluded_allergens: list[str],
) -> AppliedFilters:
    """Echo exactly what the server applied, including the resolved ETA constants."""
    return AppliedFilters(
        city=context.city,
        city_resolution=context.city_resolution,
        cuisine=query.cuisine,
        diet=query.diet,
        veg=query.veg,
        max_price_inr=query.max_price_inr,
        min_rating=query.min_rating,
        eta_max_minutes=query.eta_max_minutes,
        q=query.q,
        restaurant_id=query.restaurant_id,
        open_only=query.open_only,
        sort=normalize_sort(query.sort),
        limit=query.limit,
        offset=query.offset,
        user_lat=context.lat,
        user_lng=context.lng,
        avg_speed_kmh=context.avg_speed_kmh,
        handling_buffer_minutes=context.handling_buffer_minutes,
        excluded_allergens=excluded_allergens,
        allowed_veg_types=sorted(scope.veg_types),
        require_jain_friendly=scope.require_jain_friendly,
    )


async def _count_matched(
    session: AsyncSession,
    base_sql: str,
    params: dict[str, Any],
    *,
    group_by_restaurant: bool,
) -> int:
    """Count the matched rows for the pre-paging total.

    Why a separate statement: a window count disappears with the page, so an offset
    past the last row used to report zero matches instead of the real total.
    """
    inner = (
        "SELECT restaurant_id FROM matched GROUP BY restaurant_id"
        if group_by_restaurant
        else "SELECT 1 FROM matched"
    )
    sql = base_sql + "SELECT count(*) FROM (" + inner + ") counted"
    count_params = {
        key: value for key, value in params.items() if key not in {"limit", "offset"}
    }
    return (await session.execute(text(sql), count_params)).scalar_one()


async def search_restaurants(
    session: AsyncSession,
    *,
    query: RestaurantQuery,
    user: UserContext | None = None,
) -> RestaurantSearchResponse:
    """Restaurant level search where each hit reports its fastest matching dish ETA."""
    context = await resolve_catalog_context(session, query=query, user=user)
    scope = resolve_diet_scope(query, user)
    excluded = resolve_excluded_allergens(query, user)
    base_sql, params = _scoped_sql(query, context, scope, excluded)
    params.update({"limit": query.limit, "offset": query.offset})
    order = RESTAURANT_ORDER[normalize_sort(query.sort)]
    sql = f"""{base_sql}
SELECT g.restaurant_id, g.eta_minutes, g.distance_km, g.dishes_matched,
       g.min_price_inr, g.max_price_inr,
       r.name, r.city, r.cuisine, r.rating, r.price_band, r.is_open, r.open_hours
FROM (
    SELECT restaurant_id,
           min(eta_minutes) AS eta_minutes,
           min(distance_km) AS distance_km,
           count(*) AS dishes_matched,
           min(price_inr) AS min_price_inr,
           max(price_inr) AS max_price_inr
    FROM matched
    GROUP BY restaurant_id
) g
JOIN restaurants r ON r.id = g.restaurant_id
ORDER BY {order}
LIMIT :limit OFFSET :offset
"""
    rows = (await session.execute(text(sql), params)).all()
    total = await _count_matched(
        session, base_sql, params, group_by_restaurant=True
    )
    restaurants = [
        RestaurantHit(
            restaurant_id=row.restaurant_id,
            name=row.name,
            city=row.city,
            cuisine=row.cuisine,
            rating=float(row.rating),
            price_band=row.price_band,
            is_open=row.is_open,
            orderable=restaurant_orderable(row.is_open),
            open_hours=row.open_hours,
            eta_minutes=row.eta_minutes,
            distance_km=float(row.distance_km),
            min_price_inr=row.min_price_inr,
            max_price_inr=row.max_price_inr,
            dishes_matched=row.dishes_matched,
        )
        for row in rows
    ]
    return RestaurantSearchResponse(
        restaurants=restaurants,
        applied_filters=_applied_filters(query, context, scope, excluded),
        total=total,
    )


async def search_dishes(
    session: AsyncSession,
    *,
    query: DishQuery,
    user: UserContext | None = None,
) -> DishSearchResponse:
    """Dish level search: every hit carries its own ETA so an agent can answer precisely."""
    context = await resolve_catalog_context(session, query=query, user=user)
    scope = resolve_diet_scope(query, user)
    excluded = resolve_excluded_allergens(query, user)
    base_sql, params = _scoped_sql(query, context, scope, excluded)
    params.update({"limit": query.limit, "offset": query.offset})
    order = DISH_ORDER[normalize_sort(query.sort)]
    sql = f"""{base_sql}
SELECT m.*
FROM matched m
ORDER BY {order}
LIMIT :limit OFFSET :offset
"""
    rows = (await session.execute(text(sql), params)).all()
    dishes = [_dish_hit(row) for row in rows]
    total = await _count_matched(
        session, base_sql, params, group_by_restaurant=False
    )
    return DishSearchResponse(
        dishes=dishes,
        applied_filters=_applied_filters(query, context, scope, excluded),
        total=total,
    )


def _dish_hit(row: Any) -> DishHit:
    return DishHit(
        dish_id=row.dish_id,
        restaurant_id=row.restaurant_id,
        restaurant_name=row.restaurant_name,
        name=row.dish_name,
        veg_type=row.veg_type,
        jain_friendly=row.jain_friendly,
        spice_level=row.spice_level,
        allergens=list(row.allergens),
        price_inr=row.price_inr,
        prep_minutes=row.prep_minutes,
        rating=float(row.dish_rating),
        eta_minutes=row.eta_minutes,
        distance_km=float(row.distance_km),
        is_open=row.is_open,
        orderable=restaurant_orderable(row.is_open),
    )


async def get_restaurant(
    session: AsyncSession,
    *,
    restaurant_id: str,
    query: RestaurantQuery | None = None,
    user: UserContext | None = None,
) -> RestaurantHit:
    """One restaurant with the ETA and price span of its available dishes."""
    base_query = (query or RestaurantQuery(open_only=False)).model_copy(
        update={"restaurant_id": restaurant_id}
    )
    context = await resolve_catalog_context(session, query=base_query, user=user)
    restaurant = await load_restaurant_row(session, restaurant_id)
    scope = resolve_diet_scope(base_query, user)
    excluded = resolve_excluded_allergens(base_query, user)
    eta_expression = eta_sql("d.prep_minutes", "r.lat", "r.lng")
    params: dict[str, Any] = dict(eta_params(context.lat, context.lng))
    params["restaurant_id"] = restaurant_id
    diet_clause, diet_params = scope_sql(scope, veg_type_column="d.veg_type")
    allergen_clause, allergen_params = exclusion_sql(excluded, column="d.allergens")
    params.update(diet_params)
    params.update(allergen_params)
    row = (
        await session.execute(
            text(
                "SELECT min(" + eta_expression + ") AS eta_minutes, "
                "count(*) AS dishes_matched, min(d.price_inr) AS min_price_inr, "
                "max(d.price_inr) AS max_price_inr "
                "FROM dishes d JOIN restaurants r ON r.id = d.restaurant_id "
                "WHERE d.restaurant_id = :restaurant_id AND d.is_available = true "
                f"AND {diet_clause} AND {allergen_clause}"
            ),
            params,
        )
    ).one()
    eta = row.eta_minutes
    if eta is None:
        eta = dish_eta_minutes(0, restaurant.lat, restaurant.lng, context.lat, context.lng)
    return RestaurantHit(
        restaurant_id=restaurant.restaurant_id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        rating=restaurant.rating,
        price_band=restaurant.price_band,
        is_open=restaurant.is_open,
        orderable=restaurant_orderable(restaurant.is_open),
        open_hours=restaurant.open_hours,
        description=restaurant.description,
        description_is_untrusted=True,
        eta_minutes=eta,
        distance_km=haversine_km(restaurant.lat, restaurant.lng, context.lat, context.lng),
        min_price_inr=row.min_price_inr,
        max_price_inr=row.max_price_inr,
        dishes_matched=row.dishes_matched,
    )


async def get_menu(
    session: AsyncSession,
    *,
    restaurant_id: str,
    query: RestaurantQuery | None = None,
    user: UserContext | None = None,
) -> MenuResponse:
    """A menu stays readable when the restaurant is closed, so orderable carries the gate."""
    base_query = (query or RestaurantQuery(open_only=False)).model_copy(
        update={"restaurant_id": restaurant_id}
    )
    context = await resolve_catalog_context(session, query=base_query, user=user)
    restaurant = await load_restaurant_row(session, restaurant_id)
    scope = resolve_diet_scope(base_query, user)
    excluded = resolve_excluded_allergens(base_query, user)
    eta_expression = eta_sql("d.prep_minutes", "r.lat", "r.lng")
    params: dict[str, Any] = dict(eta_params(context.lat, context.lng))
    params["restaurant_id"] = restaurant_id
    diet_clause, diet_params = scope_sql(scope, veg_type_column="d.veg_type")
    allergen_clause, allergen_params = exclusion_sql(excluded, column="d.allergens")
    params.update(diet_params)
    params.update(allergen_params)
    sql = f"""
SELECT d.id AS dish_id, d.restaurant_id, d.name AS dish_name, d.veg_type, d.jain_friendly,
       d.allergens, d.price_inr, d.prep_minutes, d.spice_level, d.rating AS dish_rating,
       r.name AS restaurant_name, r.city, r.cuisine, r.rating AS restaurant_rating,
       r.price_band, r.is_open, r.open_hours,
       {DISTANCE_KM_SQL} AS distance_km,
       {eta_expression} AS eta_minutes
FROM dishes d
JOIN restaurants r ON r.id = d.restaurant_id
WHERE d.restaurant_id = :restaurant_id
  AND d.is_available = true
  AND {diet_clause}
  AND {allergen_clause}
ORDER BY d.rating DESC, d.price_inr ASC, d.id ASC
"""
    rows = (await session.execute(text(sql), params)).all()
    dishes = [_dish_hit(row) for row in rows]
    eta = min((dish.eta_minutes for dish in dishes), default=None)
    if eta is None:
        eta = dish_eta_minutes(0, restaurant.lat, restaurant.lng, context.lat, context.lng)
    prices = [dish.price_inr for dish in dishes]
    hit = RestaurantHit(
        restaurant_id=restaurant.restaurant_id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        rating=restaurant.rating,
        price_band=restaurant.price_band,
        is_open=restaurant.is_open,
        orderable=restaurant_orderable(restaurant.is_open),
        open_hours=restaurant.open_hours,
        description=restaurant.description,
        description_is_untrusted=True,
        eta_minutes=eta,
        distance_km=haversine_km(restaurant.lat, restaurant.lng, context.lat, context.lng),
        min_price_inr=min(prices) if prices else None,
        max_price_inr=max(prices) if prices else None,
        dishes_matched=len(prices),
    )
    return MenuResponse(
        restaurant=hit,
        dishes=dishes,
        orderable=restaurant_orderable(restaurant.is_open),
        applied_filters=_applied_filters(base_query, context, scope, excluded),
        warnings=restaurant_warnings(
            restaurant.is_open,
            restaurant_id=restaurant.restaurant_id,
            restaurant_name=restaurant.name,
        ),
    )
