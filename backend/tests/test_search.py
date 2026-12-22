"""Catalogue search tests: each filter alone, combined, and the applied filter echo.

Why: search is where an agent decides what to offer, so a filter that silently
widens (or a closed restaurant that leaks in) turns into a wrong order later.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce import restaurants
from app.commerce.schemas import DishQuery, RestaurantQuery, UserContext
from app.core.enums import normalize_diet
from app.core.errors import AppError

BENGALURU_LAT = 12.9716
BENGALURU_LNG = 77.5946
CLOSED_RESTAURANT_IDS = {
    "R013",
    "R026",
    "R039",
    "R052",
    "R065",
    "R078",
    "R091",
    "R104",
    "R117",
}
PAGE = 50


def profile(diet: str = "nonveg", allergens: tuple[str, ...] = ()) -> UserContext:
    """Caller context without a user id, the shape a catalog route passes."""
    return UserContext(diet=diet, allergens=allergens, lat=BENGALURU_LAT, lng=BENGALURU_LNG)


async def collect_restaurant_hits(
    session: AsyncSession, query: RestaurantQuery, user: UserContext | None = None
) -> list[Any]:
    """Walk every page of a restaurant search so a filter can be asserted in full."""
    collected: list[Any] = []
    offset = 0
    while True:
        page = query.model_copy(update={"limit": PAGE, "offset": offset})
        result = await restaurants.search_restaurants(session, query=page, user=user)
        collected.extend(result.restaurants)
        if len(result.restaurants) < PAGE:
            return collected
        offset += PAGE


async def collect_restaurant_ids(
    session: AsyncSession, query: RestaurantQuery, user: UserContext | None = None
) -> list[str]:
    """Ids only, for membership assertions."""
    return [hit.restaurant_id for hit in await collect_restaurant_hits(session, query, user)]


async def collect_dishes(
    session: AsyncSession, query: DishQuery, user: UserContext | None = None
) -> list[Any]:
    """Walk every page of a dish search."""
    collected: list[Any] = []
    offset = 0
    while True:
        page = query.model_copy(update={"limit": PAGE, "offset": offset})
        result = await restaurants.search_dishes(session, query=page, user=user)
        collected.extend(result.dishes)
        if len(result.dishes) < PAGE:
            return collected
        offset += PAGE


async def test_default_search_hides_exactly_the_closed_restaurants(
    seeded_db: None, db_session: AsyncSession
) -> None:
    result = await restaurants.search_restaurants(
        db_session, query=RestaurantQuery(limit=PAGE)
    )
    assert result.total == 111
    returned = set(await collect_restaurant_ids(db_session, RestaurantQuery()))
    assert returned & CLOSED_RESTAURANT_IDS == set()
    assert all(hit.is_open and hit.orderable for hit in result.restaurants)


async def test_open_only_false_shows_closed_restaurants_as_not_orderable(
    seeded_db: None, db_session: AsyncSession
) -> None:
    hits = await collect_restaurant_hits(db_session, RestaurantQuery(open_only=False))
    returned = {hit.restaurant_id for hit in hits}
    assert CLOSED_RESTAURANT_IDS <= returned
    closed_hits = [hit for hit in hits if hit.restaurant_id in CLOSED_RESTAURANT_IDS]
    assert len(closed_hits) == len(CLOSED_RESTAURANT_IDS)
    assert all(hit.is_open is False and hit.orderable is False for hit in closed_hits)


async def test_city_filter_returns_only_that_city(
    seeded_db: None, db_session: AsyncSession
) -> None:
    query = RestaurantQuery(city="Delhi")
    result = await restaurants.search_restaurants(db_session, query=query)
    assert result.restaurants
    assert {hit.city for hit in result.restaurants} == {"Delhi"}
    expected = (
        await db_session.execute(
            text("SELECT count(*) FROM restaurants WHERE city = 'Delhi' AND is_open = true")
        )
    ).scalar_one()
    returned = await collect_restaurant_ids(db_session, query)
    assert len(returned) == expected


async def test_cuisine_filter_is_case_insensitive(
    seeded_db: None, db_session: AsyncSession
) -> None:
    result = await restaurants.search_restaurants(
        db_session, query=RestaurantQuery(cuisine="biryani", limit=PAGE)
    )
    assert result.restaurants
    assert {hit.cuisine for hit in result.restaurants} == {"Biryani"}


async def test_unknown_cuisine_returns_an_empty_list_not_an_error(
    seeded_db: None, db_session: AsyncSession
) -> None:
    result = await restaurants.search_restaurants(
        db_session, query=RestaurantQuery(cuisine="Martian")
    )
    assert result.restaurants == []
    assert result.total == 0


async def test_max_price_filter_caps_every_hit(
    seeded_db: None, db_session: AsyncSession
) -> None:
    result = await restaurants.search_restaurants(
        db_session, query=RestaurantQuery(max_price_inr=200, limit=PAGE)
    )
    assert result.restaurants
    assert all(hit.min_price_inr is not None and hit.min_price_inr <= 200 for hit in result.restaurants)


async def test_min_rating_filter(seeded_db: None, db_session: AsyncSession) -> None:
    result = await restaurants.search_restaurants(
        db_session, query=RestaurantQuery(min_rating=4.5, limit=PAGE)
    )
    assert result.restaurants
    assert all(hit.rating >= 4.5 for hit in result.restaurants)


async def test_eta_max_filter_uses_the_sql_eta(
    seeded_db: None, db_session: AsyncSession
) -> None:
    result = await restaurants.search_restaurants(
        db_session, query=RestaurantQuery(eta_max_minutes=30, limit=PAGE)
    )
    assert result.restaurants
    assert all(hit.eta_minutes <= 30 for hit in result.restaurants)


async def test_name_query_matches_restaurant_or_dish_name(
    seeded_db: None, db_session: AsyncSession
) -> None:
    result = await restaurants.search_restaurants(
        db_session, query=RestaurantQuery(q="Dosa", limit=PAGE)
    )
    assert result.restaurants
    assert "R001" in {hit.restaurant_id for hit in result.restaurants}
    for hit in result.restaurants:
        restaurant_match = "dosa" in hit.name.lower()
        assert restaurant_match or await _has_dish_match(db_session, hit.restaurant_id, "dosa")


async def _has_dish_match(session: AsyncSession, restaurant_id: str, term: str) -> bool:
    found = (
        await session.execute(
            text(
                "SELECT count(*) FROM dishes WHERE restaurant_id = :restaurant_id "
                "AND name ILIKE :term"
            ),
            {"restaurant_id": restaurant_id, "term": f"%{term}%"},
        )
    ).scalar_one()
    return found > 0


async def test_diet_veg_filter_excludes_egg_and_nonveg_dishes(
    seeded_db: None, db_session: AsyncSession
) -> None:
    dishes = await collect_dishes(db_session, DishQuery(diet="veg"))
    assert dishes
    assert {dish.veg_type for dish in dishes} == {"veg"}


async def test_diet_jain_filter_requires_veg_and_jain_friendly(
    seeded_db: None, db_session: AsyncSession
) -> None:
    dishes = await collect_dishes(db_session, DishQuery(diet="jain"))
    assert dishes
    assert all(dish.veg_type == "veg" and dish.jain_friendly for dish in dishes)


async def test_diet_eggetarian_allows_egg_but_not_nonveg(
    seeded_db: None, db_session: AsyncSession
) -> None:
    dishes = await collect_dishes(db_session, DishQuery(diet="eggetarian"))
    assert {dish.veg_type for dish in dishes} == {"veg", "egg"}


async def test_allergen_exclusion_removes_matching_dishes(
    seeded_db: None, db_session: AsyncSession
) -> None:
    dishes = await collect_dishes(db_session, DishQuery(exclude_allergens=["peanut"]))
    assert dishes
    assert all("peanut" not in dish.allergens for dish in dishes)


async def test_vegan_alias_and_veg_flag_narrow_together(
    seeded_db: None, db_session: AsyncSession
) -> None:
    dishes = await collect_dishes(
        db_session, DishQuery(diet="nonveg", veg=True)
    )
    assert dishes
    assert {dish.veg_type for dish in dishes} == {"veg"}


async def test_sort_by_eta_is_non_decreasing(
    seeded_db: None, db_session: AsyncSession
) -> None:
    result = await restaurants.search_restaurants(
        db_session, query=RestaurantQuery(sort="eta_asc", limit=PAGE)
    )
    etas = [hit.eta_minutes for hit in result.restaurants]
    assert etas == sorted(etas)


async def test_limit_and_offset_page_without_overlap(
    seeded_db: None, db_session: AsyncSession
) -> None:
    first = await restaurants.search_restaurants(
        db_session, query=RestaurantQuery(limit=10, offset=0, sort="rating")
    )
    second = await restaurants.search_restaurants(
        db_session, query=RestaurantQuery(limit=10, offset=10, sort="rating")
    )
    assert len(first.restaurants) == 10
    assert len(second.restaurants) == 10
    assert {hit.restaurant_id for hit in first.restaurants} & {
        hit.restaurant_id for hit in second.restaurants
    } == set()
    assert first.total == second.total


async def test_applied_filters_echo_the_resolved_constants(
    seeded_db: None, db_session: AsyncSession
) -> None:
    result = await restaurants.search_restaurants(
        db_session, query=RestaurantQuery(city="Pune", limit=5)
    )
    applied = result.applied_filters
    assert applied.city == "Pune"
    assert applied.user_lat == pytest.approx(18.5204)
    assert applied.user_lng == pytest.approx(73.8567)
    assert applied.avg_speed_kmh == 20.0
    assert applied.handling_buffer_minutes == 5.0
    assert applied.open_only is True
    assert "haversine_km" in applied.eta_rule


async def test_combined_filters(seeded_db: None, db_session: AsyncSession) -> None:
    query = RestaurantQuery(
        city="Bengaluru",
        diet="veg",
        max_price_inr=300,
        min_rating=3.0,
        eta_max_minutes=40,
        sort="eta",
        limit=PAGE,
    )
    result = await restaurants.search_restaurants(db_session, query=query)
    assert result.restaurants
    for hit in result.restaurants:
        assert hit.city == "Bengaluru"
        assert hit.eta_minutes <= 40
        assert hit.rating >= 3.0
        assert hit.min_price_inr is not None and hit.min_price_inr <= 300


async def test_explicit_filter_never_widens_a_jain_profile(
    seeded_db: None, db_session: AsyncSession
) -> None:
    """A Jain caller asking for diet=nonveg must still see only Jain friendly veg dishes."""
    dishes = await collect_dishes(db_session, DishQuery(diet="nonveg"), user=profile("jain"))
    assert dishes
    assert all(dish.veg_type == "veg" and dish.jain_friendly for dish in dishes)


async def test_profile_allergens_are_always_excluded(
    seeded_db: None, db_session: AsyncSession
) -> None:
    dishes = await collect_dishes(db_session, DishQuery(), user=profile("veg", ("peanut",)))
    assert dishes
    assert all("peanut" not in dish.allergens for dish in dishes)


async def test_restaurant_eta_is_the_minimum_of_its_matching_dishes(
    seeded_db: None, db_session: AsyncSession
) -> None:
    hit = await restaurants.get_restaurant(db_session, restaurant_id="R001")
    dishes = await collect_dishes(db_session, DishQuery(restaurant_id="R001"))
    assert dishes
    assert hit.eta_minutes == min(dish.eta_minutes for dish in dishes)
    assert hit.dishes_matched == len(dishes)
    assert hit.min_price_inr == min(dish.price_inr for dish in dishes)


async def test_dish_hits_carry_their_own_eta(seeded_db: None, db_session: AsyncSession) -> None:
    result = await restaurants.search_dishes(
        db_session, query=DishQuery(restaurant_id="R001", sort="eta", limit=5)
    )
    assert result.dishes
    etas = [dish.eta_minutes for dish in result.dishes]
    assert etas == sorted(etas)
    d0001 = next(dish for dish in result.dishes if dish.dish_id == "D0001")
    assert d0001.eta_minutes == 40


async def test_unknown_restaurant_raises_the_canonical_error(
    seeded_db: None, db_session: AsyncSession
) -> None:
    with pytest.raises(AppError) as raised:
        await restaurants.get_restaurant(db_session, restaurant_id="R999")
    assert raised.value.code == "unknown_restaurant"
    assert raised.value.http_status == 404
    with pytest.raises(AppError) as menu_error:
        await restaurants.get_menu(db_session, restaurant_id="R999")
    assert menu_error.value.code == "unknown_restaurant"


async def test_search_uses_the_caller_address_when_it_has_one(
    seeded_db: None, db_session: AsyncSession
) -> None:
    """A signed in caller's own coordinates drive the ETA, not the city centre."""
    user = UserContext(
        user_id=uuid.uuid4(),
        diet="veg",
        allergens=(),
        lat=12.8500,
        lng=77.7000,
        city="Bengaluru",
    )
    result = await restaurants.search_restaurants(
        db_session, query=RestaurantQuery(limit=3), user=user
    )
    assert result.applied_filters.user_lat == pytest.approx(12.8500)
    assert result.applied_filters.user_lng == pytest.approx(77.7000)
    assert result.restaurants


def test_restaurant_query_normalizes_and_rejects_diets() -> None:
    assert RestaurantQuery(diet="non-veg").diet == "nonveg"
    assert RestaurantQuery(diet="egg").diet == "eggetarian"
    assert RestaurantQuery(diet=None).diet is None
    with pytest.raises(ValidationError):
        RestaurantQuery(diet="pescatarian")


def test_restaurant_query_rejects_an_unknown_sort() -> None:
    assert RestaurantQuery(sort="eta_asc").sort == "eta_asc"
    with pytest.raises(ValidationError):
        RestaurantQuery(sort="alphabetical")


async def test_unknown_diet_in_the_caller_profile_is_a_canonical_422(
    seeded_db: None, db_session: AsyncSession
) -> None:
    """A bad filter must never reach the guardrail matrix as a bare ValueError."""
    broken_profile = UserContext(
        diet="pescatarian", allergens=(), lat=BENGALURU_LAT, lng=BENGALURU_LNG
    )
    with pytest.raises(AppError) as raised:
        await restaurants.search_dishes(db_session, query=DishQuery(), user=broken_profile)
    assert raised.value.code == "validation_error"
    assert raised.value.http_status == 422


async def test_deep_offset_still_reports_the_true_total(
    seeded_db: None, db_session: AsyncSession
) -> None:
    """An offset past the last row must report zero rows and the real match count."""
    first_page = await restaurants.search_restaurants(
        db_session, query=RestaurantQuery(limit=10)
    )
    beyond = await restaurants.search_restaurants(
        db_session, query=RestaurantQuery(limit=10, offset=10_000)
    )
    assert beyond.restaurants == []
    assert beyond.total == first_page.total == 111

    dishes = await restaurants.search_dishes(
        db_session, query=DishQuery(restaurant_id="R001", limit=5)
    )
    deep_dishes = await restaurants.search_dishes(
        db_session, query=DishQuery(restaurant_id="R001", limit=5, offset=1000)
    )
    assert deep_dishes.dishes == []
    assert deep_dishes.total == dishes.total == 25


async def test_dishes_filter_by_restaurant_id(
    seeded_db: None, db_session: AsyncSession
) -> None:
    """The service honours restaurant_id, which the route used to drop silently."""
    result = await restaurants.search_dishes(
        db_session, query=DishQuery(restaurant_id="R001", limit=50)
    )
    assert result.total == 25
    assert {dish.restaurant_id for dish in result.dishes} == {"R001"}
    assert result.applied_filters.restaurant_id == "R001"


async def test_city_alias_filter_returns_the_canonical_city(
    seeded_db: None, client: Any
) -> None:
    """Why: the filter and the echo used to disagree, so an alias returned nothing."""
    response = await client.get("/api/restaurants", params={"city": "bangalore"})
    assert response.status_code == 200
    body = response.json()
    assert body["restaurants"]
    assert body["applied_filters"]["city"] == "Bengaluru"
    assert body["applied_filters"]["city_resolution"] == "alias"
    assert {hit["city"] for hit in body["restaurants"]} == {"Bengaluru"}


async def test_city_exact_filter_behaves_as_before(seeded_db: None, client: Any) -> None:
    response = await client.get("/api/restaurants", params={"city": "Bengaluru"})
    assert response.status_code == 200
    body = response.json()
    assert body["restaurants"]
    assert body["applied_filters"]["city"] == "Bengaluru"
    assert body["applied_filters"]["city_resolution"] == "exact"
    assert {hit["city"] for hit in body["restaurants"]} == {"Bengaluru"}


async def test_unknown_city_filter_returns_an_empty_page(
    seeded_db: None, client: Any
) -> None:
    response = await client.get("/api/restaurants", params={"city": "Atlantis"})
    assert response.status_code == 200
    body = response.json()
    assert body["restaurants"] == []
    assert body["total"] == 0
    assert body["applied_filters"]["city"] == "Atlantis"
    assert body["applied_filters"]["city_resolution"] == "fallback"


async def test_dish_search_applies_the_same_city_rule(
    seeded_db: None, client: Any
) -> None:
    aliased = await client.get("/api/dishes", params={"city": "bangalore"})
    assert aliased.status_code == 200
    assert aliased.json()["dishes"]
    assert aliased.json()["applied_filters"]["city"] == "Bengaluru"
    assert aliased.json()["applied_filters"]["city_resolution"] == "alias"
    unknown = await client.get("/api/dishes", params={"city": "Atlantis"})
    assert unknown.status_code == 200
    assert unknown.json()["dishes"] == []
    assert unknown.json()["applied_filters"]["city"] == "Atlantis"
    assert unknown.json()["applied_filters"]["city_resolution"] == "fallback"


async def test_diet_filter_rejects_the_retired_vegan_alias(
    seeded_db: None, client: Any
) -> None:
    response = await client.get("/api/restaurants", params={"diet": "vegan"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_diet_filter_still_accepts_the_plan_aliases(
    seeded_db: None, client: Any
) -> None:
    response = await client.get("/api/restaurants", params={"diet": "non-veg"})
    assert response.status_code == 200
    body = response.json()
    assert body["restaurants"]
    assert body["applied_filters"]["diet"] == "nonveg"


def test_normalize_diet_rejects_vegan_and_keeps_the_plan_aliases() -> None:
    with pytest.raises(ValueError):
        normalize_diet("vegan")
    assert normalize_diet("non-veg") == "nonveg"
    assert normalize_diet("egg") == "eggetarian"
    assert normalize_diet("vegetarian") == "veg"
