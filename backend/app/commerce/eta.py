"""Delivery ETA in Python, mirroring the SQL function twiggy_eta_minutes.

Why two implementations: SQL is used for filtering and sorting so the database
does the work, Python is used for single dish answers and order promises. They
must not diverge, so the radius, speed and buffer live here once and a test
compares both over every dish and city centre.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from app.core.config import get_settings

EARTH_RADIUS_KM = 6371.0088
MINUTES_PER_HOUR = 60.0

# Bind parameter names shared with the SQL snippet below and with search filters.
USER_LAT_PARAM = "user_lat"
USER_LNG_PARAM = "user_lng"
SPEED_PARAM = "avg_speed_kmh"
BUFFER_PARAM = "handling_buffer_minutes"


def eta_constants() -> tuple[float, float]:
    """Resolved (avg speed km/h, handling buffer minutes) from settings."""
    settings = get_settings()
    return settings.avg_city_speed_kmh, settings.handling_buffer_minutes


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great circle distance in kilometres between two points."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lng2 - lng1)
    a = (
        math.sin(delta_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2
    )
    return 2.0 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def travel_minutes(distance_km: float, avg_speed_kmh: float | None = None) -> float:
    """Travel time at the documented average city speed."""
    speed = avg_speed_kmh if avg_speed_kmh is not None else eta_constants()[0]
    if speed <= 0:
        raise ValueError("avg_speed_kmh must be positive")
    return distance_km / speed * MINUTES_PER_HOUR


def dish_eta_minutes(
    prep_minutes: int,
    restaurant_lat: float,
    restaurant_lng: float,
    user_lat: float,
    user_lng: float,
    *,
    avg_speed_kmh: float | None = None,
    handling_buffer_minutes: float | None = None,
) -> int:
    """Prep plus travel plus the fixed handling buffer, rounded up to whole minutes."""
    speed, buffer = eta_constants()
    if avg_speed_kmh is not None:
        speed = avg_speed_kmh
    if handling_buffer_minutes is not None:
        buffer = handling_buffer_minutes
    distance = haversine_km(restaurant_lat, restaurant_lng, user_lat, user_lng)
    return int(math.ceil(prep_minutes + travel_minutes(distance, speed) + buffer))


def restaurant_eta_minutes(
    prep_minutes: Sequence[int],
    restaurant_lat: float,
    restaurant_lng: float,
    user_lat: float,
    user_lng: float,
    *,
    avg_speed_kmh: float | None = None,
    handling_buffer_minutes: float | None = None,
) -> int | None:
    """Fastest ETA across the dishes that matched the filters, None when empty.

    Why the minimum: a restaurant arrival promise is the quickest thing the user
    can actually order from it, so one slow dish must not inflate the estimate.
    """
    if not prep_minutes:
        return None
    speed, buffer = eta_constants()
    if avg_speed_kmh is not None:
        speed = avg_speed_kmh
    if handling_buffer_minutes is not None:
        buffer = handling_buffer_minutes
    distance = haversine_km(restaurant_lat, restaurant_lng, user_lat, user_lng)
    travel = travel_minutes(distance, speed)
    return min(int(math.ceil(prep + travel + buffer)) for prep in prep_minutes)


def eta_sql(
    prep_expression: str, restaurant_lat: str, restaurant_lng: str
) -> str:
    """SQL expression calling the migration's function with the shared params.

    Why one snippet: the eta_max filter, the eta sort and the returned value all
    use this expression, so SQL and Python cannot compute different numbers.
    """
    return (
        "twiggy_eta_minutes("
        f"{prep_expression}, {restaurant_lat}, {restaurant_lng}, "
        f"CAST(:{USER_LAT_PARAM} AS double precision), "
        f"CAST(:{USER_LNG_PARAM} AS double precision), "
        f"CAST(:{SPEED_PARAM} AS double precision), "
        f"CAST(:{BUFFER_PARAM} AS double precision))"
    )


def eta_params(
    user_lat: float,
    user_lng: float,
    *,
    avg_speed_kmh: float | None = None,
    handling_buffer_minutes: float | None = None,
) -> dict[str, float]:
    """Bind parameters matching eta_sql, resolved from settings when omitted."""
    speed, buffer = eta_constants()
    return {
        USER_LAT_PARAM: user_lat,
        USER_LNG_PARAM: user_lng,
        SPEED_PARAM: avg_speed_kmh if avg_speed_kmh is not None else speed,
        BUFFER_PARAM: (
            handling_buffer_minutes if handling_buffer_minutes is not None else buffer
        ),
    }
