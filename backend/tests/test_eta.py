"""ETA tests: the Python formula, the SQL function, and their agreement.

Why: their tests check the ETA they are quoted, and search filters in SQL while
single answers come from Python, so the two implementations are compared over the
whole catalogue and a divergence fails the suite.
"""

from __future__ import annotations

import math

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce.eta import (
    EARTH_RADIUS_KM,
    dish_eta_minutes,
    eta_constants,
    haversine_km,
    restaurant_eta_minutes,
    travel_minutes,
)
from app.core.config import Settings

BENGALURU_LAT = 12.9716
BENGALURU_LNG = 77.5946
R001_LAT = 13.04221
R001_LNG = 77.61355
R001_PREP = 10
# Hand computed from the dataset coordinates before writing any code.
R001_HAND_DISTANCE_KM = 8.1154767

CITY_CENTRES = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}


def test_haversine_matches_hand_computed_distances() -> None:
    """R001 to the Bengaluru centre, and one degree of longitude at the equator."""
    distance = haversine_km(R001_LAT, R001_LNG, BENGALURU_LAT, BENGALURU_LNG)
    assert abs(distance - R001_HAND_DISTANCE_KM) < 0.01
    one_degree = haversine_km(0.0, 0.0, 0.0, 1.0)
    assert abs(one_degree - math.radians(1.0) * EARTH_RADIUS_KM) < 0.01
    assert abs(one_degree - 111.1949) < 0.01


def test_haversine_is_symmetric_and_zero_for_the_same_point() -> None:
    forward = haversine_km(R001_LAT, R001_LNG, BENGALURU_LAT, BENGALURU_LNG)
    backward = haversine_km(BENGALURU_LAT, BENGALURU_LNG, R001_LAT, R001_LNG)
    assert forward == pytest.approx(backward, abs=1e-12)
    assert haversine_km(BENGALURU_LAT, BENGALURU_LNG, BENGALURU_LAT, BENGALURU_LNG) == 0.0


def test_travel_time_uses_the_documented_city_speed() -> None:
    speed, _buffer = eta_constants()
    assert travel_minutes(R001_HAND_DISTANCE_KM) == pytest.approx(
        R001_HAND_DISTANCE_KM / speed * 60.0
    )


def test_dish_eta_matches_the_hand_computation() -> None:
    """D0001 from the Bengaluru centre: prep 10, about 24.4 minutes of travel, buffer 5."""
    _speed, buffer = eta_constants()
    travel = R001_HAND_DISTANCE_KM / 20.0 * 60.0
    expected = math.ceil(R001_PREP + travel + buffer)
    assert expected == 40
    assert dish_eta_minutes(
        R001_PREP, R001_LAT, R001_LNG, BENGALURU_LAT, BENGALURU_LNG
    ) == expected


def test_eta_is_never_below_prep_time() -> None:
    for prep in (0, 1, 10, 30, 120):
        assert dish_eta_minutes(prep, R001_LAT, R001_LNG, BENGALURU_LAT, BENGALURU_LNG) >= prep


def test_eta_is_monotone_in_distance() -> None:
    """Moving the delivery address further away can never shorten the promise."""
    previous = 0
    for kilometres in range(0, 31):
        offset = kilometres / 111.0
        eta = dish_eta_minutes(R001_PREP, R001_LAT, R001_LNG, R001_LAT + offset, R001_LNG)
        assert eta >= previous
        previous = eta


def test_restaurant_eta_is_the_minimum_over_matching_dishes() -> None:
    prep_minutes = [30, 10, 25]
    fastest = restaurant_eta_minutes(
        prep_minutes, R001_LAT, R001_LNG, BENGALURU_LAT, BENGALURU_LNG
    )
    assert fastest == dish_eta_minutes(10, R001_LAT, R001_LNG, BENGALURU_LAT, BENGALURU_LNG)
    assert restaurant_eta_minutes([], R001_LAT, R001_LNG, BENGALURU_LAT, BENGALURU_LNG) is None


async def test_python_and_sql_eta_agree_for_every_dish_and_city(
    seeded_db: None, db_session: AsyncSession, settings: Settings
) -> None:
    """All 3,000 dishes against all 6 city centres, one SQL result set, one Python pass."""
    speed = settings.avg_city_speed_kmh
    buffer = settings.handling_buffer_minutes
    rows = (
        await db_session.execute(
            text(
                "SELECT d.id AS dish_id, d.prep_minutes, r.lat, r.lng, c.name AS city, "
                "c.lat AS user_lat, c.lng AS user_lng, "
                "twiggy_eta_minutes(d.prep_minutes, r.lat, r.lng, c.lat, c.lng, "
                ":speed, :buffer) AS sql_eta "
                "FROM dishes d "
                "JOIN restaurants r ON r.id = d.restaurant_id "
                "CROSS JOIN cities c"
            ),
            {"speed": speed, "buffer": buffer},
        )
    ).all()
    assert len(rows) == 3000 * len(CITY_CENTRES)
    mismatches = [
        (row.dish_id, row.city, row.sql_eta, dish_eta_minutes(
            row.prep_minutes, row.lat, row.lng, row.user_lat, row.user_lng
        ))
        for row in rows
        if row.sql_eta
        != dish_eta_minutes(row.prep_minutes, row.lat, row.lng, row.user_lat, row.user_lng)
    ]
    assert mismatches == []


def test_eta_does_not_depend_on_wall_clock_time(frozen_clock) -> None:
    """ETA is a spatial function, so time travel in tests must not move it."""
    first = dish_eta_minutes(R001_PREP, R001_LAT, R001_LNG, BENGALURU_LAT, BENGALURU_LNG)
    frozen_clock.advance(minutes=600)
    second = dish_eta_minutes(R001_PREP, R001_LAT, R001_LNG, BENGALURU_LAT, BENGALURU_LNG)
    assert first == second
