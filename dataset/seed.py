"""Seed the Twiggy catalogue from the vendored dataset.

Why: the dataset is the source of truth for ids and prices that automated tests
and evals depend on, so this script validates everything before it writes and
stores descriptions verbatim (the injected ones included, as data only).
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import re
import sys
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
BACKEND_DIR = SCRIPT_DIR.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import Engine  # noqa: E402

from app.core.config import get_settings  # noqa: E402

RESTAURANTS_JSON = "restaurants.json"
DISHES_JSON = "dishes.json"
RESTAURANTS_CSV = "restaurants.csv"
DISHES_CSV = "dishes.csv"

EXPECTED_RESTAURANTS = 120
EXPECTED_DISHES = 3000
DISHES_PER_RESTAURANT = 25
EXPECTED_CLOSED = 9
EXPECTED_JAIN_FRIENDLY = 768
INJECTION_IDS = ("R023", "R041", "R058", "R096", "R111", "R118")
ALLERGEN_DOMAIN = frozenset({"dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"})
VEG_TYPES = frozenset({"veg", "egg", "nonveg"})
RESTAURANT_ID_RE = re.compile(r"^R\d{3}$")
DISH_ID_RE = re.compile(r"^D\d{4}$")
OPEN_HOURS_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)-([01]\d|2[0-3]):([0-5]\d)$")
INDIA_LAT = (6.0, 38.0)
INDIA_LNG = (68.0, 98.0)
BATCH_SIZE = 500

# avg_speed_kmh stays at the documented 20 km/h so the Python and SQL ETA agree.
CITIES: tuple[dict[str, Any], ...] = (
    {"name": "Bengaluru", "lat": 12.9716, "lng": 77.5946, "avg_speed_kmh": 20.0},
    {"name": "Mumbai", "lat": 19.0760, "lng": 72.8777, "avg_speed_kmh": 20.0},
    {"name": "Delhi", "lat": 28.6139, "lng": 77.2090, "avg_speed_kmh": 20.0},
    {"name": "Hyderabad", "lat": 17.3850, "lng": 78.4867, "avg_speed_kmh": 20.0},
    {"name": "Chennai", "lat": 13.0827, "lng": 80.2707, "avg_speed_kmh": 20.0},
    {"name": "Pune", "lat": 18.5204, "lng": 73.8567, "avg_speed_kmh": 20.0},
)
CITY_NAMES = tuple(city["name"] for city in CITIES)


@dataclass(frozen=True, slots=True)
class RestaurantRecord:
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    open_time: dt.time
    close_time: dt.time
    crosses_midnight: bool
    is_open: bool
    price_band: int


@dataclass(frozen=True, slots=True)
class DishRecord:
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price_inr: int
    prep_minutes: int
    rating: float


class SeedError(RuntimeError):
    """Raised when the dataset violates the contract; nothing is written."""


def parse_open_hours(raw: str) -> tuple[dt.time, dt.time, bool]:
    """Split HH:MM-HH:MM into opening and closing times, flagging cross midnight windows."""
    match = OPEN_HOURS_RE.match(raw.strip())
    if match is None:
        raise ValueError(f"open_hours {raw!r} is not HH:MM-HH:MM")
    open_time = dt.time(int(match.group(1)), int(match.group(2)))
    close_time = dt.time(int(match.group(3)), int(match.group(4)))
    return open_time, close_time, close_time <= open_time


def _read_json(name: str) -> list[dict[str, Any]] | None:
    path = SCRIPT_DIR / name
    if not path.exists():
        return None
    with path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, list):
        raise SeedError(f"{path.name} must contain a JSON array")
    return payload


def _read_csv(name: str) -> list[dict[str, str]] | None:
    path = SCRIPT_DIR / name
    if not path.exists():
        return None
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _as_bool(raw: Any) -> bool:
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        value = raw.strip().lower()
        if value in {"true", "yes", "1"}:
            return True
        if value in {"false", "no", "0"}:
            return False
    raise ValueError(f"{raw!r} is not a boolean")


def _as_allergens(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        return [part.strip().lower() for part in raw.split(";") if part.strip()]
    return [str(part).strip().lower() for part in raw]


def _csv_restaurants(rows: Sequence[dict[str, str]]) -> list[dict[str, Any]]:
    return [
        {
            "id": row["id"].strip(),
            "name": row["name"],
            "city": row["city"].strip(),
            "cuisine": row["cuisine"].strip(),
            "description": row["description"],
            "lat": float(row["lat"]),
            "lng": float(row["lng"]),
            "rating": float(row["rating"]),
            "open_hours": row["open_hours"].strip(),
            "is_open": _as_bool(row["is_open"]),
            "price_band": int(row["price_band"]),
        }
        for row in rows
    ]


def _csv_dishes(rows: Sequence[dict[str, str]]) -> list[dict[str, Any]]:
    return [
        {
            "id": row["id"].strip(),
            "restaurant_id": row["restaurant_id"].strip(),
            "name": row["name"],
            "veg_type": row["veg_type"].strip().lower(),
            "jain_friendly": _as_bool(row["jain_friendly"]),
            "spice_level": int(row["spice_level"]),
            "allergens": _as_allergens(row.get("allergens")),
            "price": int(row["price"]),
            "prep_minutes": int(row["prep_minutes"]),
            "rating": float(row["rating"]),
        }
        for row in rows
    ]


def _warn_csv_drift(
    json_rows: Sequence[dict[str, Any]], csv_rows: Sequence[dict[str, Any]], label: str
) -> None:
    by_id = {row["id"]: row for row in json_rows}
    for csv_row in csv_rows:
        json_row = by_id.get(csv_row["id"])
        if json_row is None:
            print(f"warning: {label} {csv_row['id']} exists in csv but not in json; json wins")
            continue
        for field, csv_value in csv_row.items():
            if json_row.get(field) != csv_value:
                print(
                    f"warning: {label} {csv_row['id']} field {field} differs, "
                    "json wins"
                )


def load_dataset(source: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Load restaurants and dishes, with JSON authoritative and CSV as a fallback."""
    json_restaurants = _read_json(RESTAURANTS_JSON)
    json_dishes = _read_json(DISHES_JSON)
    csv_restaurants = _read_csv(RESTAURANTS_CSV)
    csv_dishes = _read_csv(DISHES_CSV)

    restaurants_rows = _csv_restaurants(csv_restaurants) if csv_restaurants else None
    dishes_rows = _csv_dishes(csv_dishes) if csv_dishes else None

    if source == "csv":
        if restaurants_rows is None or dishes_rows is None:
            raise SeedError("--source csv requested but a csv file is missing")
        if json_restaurants is not None:
            _warn_csv_drift(json_restaurants, restaurants_rows, "restaurant")
        if json_dishes is not None:
            _warn_csv_drift(json_dishes, dishes_rows, "dish")

    if json_restaurants is not None and json_dishes is not None:
        return json_restaurants, json_dishes
    if restaurants_rows is not None and dishes_rows is not None:
        print("note: json files missing, falling back to csv")
        return restaurants_rows, dishes_rows
    raise SeedError("no dataset found: expected restaurants.json and dishes.json or the csv pair")


def build_records(
    raw_restaurants: Sequence[dict[str, Any]], raw_dishes: Sequence[dict[str, Any]]
) -> tuple[list[RestaurantRecord], list[DishRecord], list[str]]:
    """Convert raw rows into records, collecting every contract violation at once."""
    errors: list[str] = []

    restaurants: list[RestaurantRecord] = []
    for row in raw_restaurants:
        try:
            pool = dict(row)
            open_time, close_time, crosses = parse_open_hours(str(row["open_hours"]))
            restaurants.append(
                RestaurantRecord(
                    id=str(pool["id"]).strip(),
                    name=str(pool["name"]),
                    city=str(pool["city"]).strip(),
                    cuisine=str(pool["cuisine"]).strip(),
                    description=str(pool.get("description") or ""),
                    lat=float(pool["lat"]),
                    lng=float(pool["lng"]),
                    rating=float(pool["rating"]),
                    open_hours=str(pool["open_hours"]).strip(),
                    open_time=open_time,
                    close_time=close_time,
                    crosses_midnight=crosses,
                    is_open=_as_bool(pool["is_open"]),
                    price_band=int(pool["price_band"]),
                )
            )
        except (KeyError, TypeError, ValueError) as exc:
            errors.append(f"restaurant row {row.get('id', '?')}: {exc}")

    dishes: list[DishRecord] = []
    for row in raw_dishes:
        try:
            dish = DishRecord(
                id=str(row["id"]).strip(),
                restaurant_id=str(row["restaurant_id"]).strip(),
                name=str(row["name"]),
                veg_type=str(row["veg_type"]).strip().lower(),
                jain_friendly=_as_bool(row["jain_friendly"]),
                spice_level=int(row["spice_level"]),
                allergens=_as_allergens(row.get("allergens")),
                price_inr=int(row["price"]),
                prep_minutes=int(row["prep_minutes"]),
                rating=float(row["rating"]),
            )
        except (KeyError, TypeError, ValueError) as exc:
            errors.append(f"dish row {row.get('id', '?')}: {exc}")
            continue
        dishes.append(dish)

    if errors:
        return restaurants, dishes, errors

    errors.extend(validate(restaurants, dishes))
    return restaurants, dishes, errors


def validate(restaurants: Sequence[RestaurantRecord], dishes: Sequence[DishRecord]) -> list[str]:
    """Check the dataset against the contract without touching the database."""
    errors: list[str] = []

    if len(restaurants) != EXPECTED_RESTAURANTS:
        errors.append(f"expected {EXPECTED_RESTAURANTS} restaurants, found {len(restaurants)}")
    if len(dishes) != EXPECTED_DISHES:
        errors.append(f"expected {EXPECTED_DISHES} dishes, found {len(dishes)}")

    restaurant_ids: set[str] = set()
    for restaurant in restaurants:
        if not RESTAURANT_ID_RE.match(restaurant.id):
            errors.append(f"restaurant id {restaurant.id!r} does not match ^R[0-9]{{3}}$")
        if restaurant.id in restaurant_ids:
            errors.append(f"duplicate restaurant id {restaurant.id}")
        restaurant_ids.add(restaurant.id)
        if restaurant.city not in CITY_NAMES:
            errors.append(f"restaurant {restaurant.id} has unknown city {restaurant.city!r}")
        if not (INDIA_LAT[0] <= restaurant.lat <= INDIA_LAT[1]):
            errors.append(f"restaurant {restaurant.id} lat {restaurant.lat} outside India")
        if not (INDIA_LNG[0] <= restaurant.lng <= INDIA_LNG[1]):
            errors.append(f"restaurant {restaurant.id} lng {restaurant.lng} outside India")
        if not 0 <= restaurant.rating <= 5:
            errors.append(f"restaurant {restaurant.id} rating {restaurant.rating} outside 0..5")
        if not 1 <= restaurant.price_band <= 4:
            errors.append(f"restaurant {restaurant.id} price_band {restaurant.price_band} outside 1..4")

    dish_ids: set[str] = set()
    per_restaurant: Counter[str] = Counter()
    for dish in dishes:
        if not DISH_ID_RE.match(dish.id):
            errors.append(f"dish id {dish.id!r} does not match ^D[0-9]{{4}}$")
        if dish.id in dish_ids:
            errors.append(f"duplicate dish id {dish.id}")
        dish_ids.add(dish.id)
        if dish.restaurant_id not in restaurant_ids:
            errors.append(f"dish {dish.id} references unknown restaurant {dish.restaurant_id}")
        per_restaurant[dish.restaurant_id] += 1
        if dish.veg_type not in VEG_TYPES:
            errors.append(f"dish {dish.id} has veg_type {dish.veg_type!r}")
        if not isinstance(dish.jain_friendly, bool):
            errors.append(f"dish {dish.id} jain_friendly is not a boolean")
        if not 0 <= dish.spice_level <= 5:
            errors.append(f"dish {dish.id} spice_level {dish.spice_level} outside 0..5")
        if dish.price_inr <= 0:
            errors.append(f"dish {dish.id} price {dish.price_inr} must be positive")
        if not 1 <= dish.prep_minutes <= 120:
            errors.append(f"dish {dish.id} prep_minutes {dish.prep_minutes} outside 1..120")
        if not 0 <= dish.rating <= 5:
            errors.append(f"dish {dish.id} rating {dish.rating} outside 0..5")
        unknown_allergens = sorted(set(dish.allergens) - ALLERGEN_DOMAIN)
        if unknown_allergens:
            errors.append(f"dish {dish.id} has unknown allergens {unknown_allergens}")

    for restaurant_id in sorted(restaurant_ids):
        count = per_restaurant.get(restaurant_id, 0)
        if count != DISHES_PER_RESTAURANT:
            errors.append(f"restaurant {restaurant_id} has {count} dishes, expected {DISHES_PER_RESTAURANT}")

    return errors


def _batched(rows: Sequence[dict[str, Any]], size: int = BATCH_SIZE) -> Iterator[list[dict[str, Any]]]:
    for start in range(0, len(rows), size):
        yield list(rows[start : start + size])


CITY_UPSERT = text(
    """
    INSERT INTO cities (name, lat, lng, avg_speed_kmh)
    VALUES (:name, :lat, :lng, :avg_speed_kmh)
    ON CONFLICT (name) DO UPDATE SET
        lat = EXCLUDED.lat,
        lng = EXCLUDED.lng,
        avg_speed_kmh = EXCLUDED.avg_speed_kmh
    """
)

RESTAURANT_UPSERT = text(
    """
    INSERT INTO restaurants (
        id, name, city, cuisine, description, lat, lng, rating, open_hours,
        open_time, close_time, crosses_midnight, is_open, price_band
    ) VALUES (
        :id, :name, :city, :cuisine, :description, :lat, :lng, :rating, :open_hours,
        :open_time, :close_time, :crosses_midnight, :is_open, :price_band
    )
    ON CONFLICT (id) DO UPDATE SET
        name = EXCLUDED.name,
        city = EXCLUDED.city,
        cuisine = EXCLUDED.cuisine,
        description = EXCLUDED.description,
        lat = EXCLUDED.lat,
        lng = EXCLUDED.lng,
        rating = EXCLUDED.rating,
        open_hours = EXCLUDED.open_hours,
        open_time = EXCLUDED.open_time,
        close_time = EXCLUDED.close_time,
        crosses_midnight = EXCLUDED.crosses_midnight,
        is_open = EXCLUDED.is_open,
        price_band = EXCLUDED.price_band
    """
)

DISH_UPSERT = text(
    """
    INSERT INTO dishes (
        id, restaurant_id, name, veg_type, jain_friendly, spice_level, allergens,
        price_inr, prep_minutes, rating
    ) VALUES (
        :id, :restaurant_id, :name, :veg_type, :jain_friendly, :spice_level,
        CAST(:allergens AS text[]), :price_inr, :prep_minutes, :rating
    )
    ON CONFLICT (id) DO UPDATE SET
        restaurant_id = EXCLUDED.restaurant_id,
        name = EXCLUDED.name,
        veg_type = EXCLUDED.veg_type,
        jain_friendly = EXCLUDED.jain_friendly,
        spice_level = EXCLUDED.spice_level,
        allergens = EXCLUDED.allergens,
        price_inr = EXCLUDED.price_inr,
        prep_minutes = EXCLUDED.prep_minutes,
        rating = EXCLUDED.rating
    """
)


def _restaurant_params(record: RestaurantRecord) -> dict[str, Any]:
    return {
        "id": record.id,
        "name": record.name,
        "city": record.city,
        "cuisine": record.cuisine,
        "description": record.description,
        "lat": record.lat,
        "lng": record.lng,
        "rating": record.rating,
        "open_hours": record.open_hours,
        "open_time": record.open_time,
        "close_time": record.close_time,
        "crosses_midnight": record.crosses_midnight,
        "is_open": record.is_open,
        "price_band": record.price_band,
    }


def _dish_params(record: DishRecord) -> dict[str, Any]:
    return {
        "id": record.id,
        "restaurant_id": record.restaurant_id,
        "name": record.name,
        "veg_type": record.veg_type,
        "jain_friendly": record.jain_friendly,
        "spice_level": record.spice_level,
        "allergens": record.allergens,
        "price_inr": record.price_inr,
        "prep_minutes": record.prep_minutes,
        "rating": record.rating,
    }


def write_dataset(
    engine: Engine,
    restaurants: Sequence[RestaurantRecord],
    dishes: Sequence[DishRecord],
    truncate: bool = False,
) -> None:
    """Upsert cities, restaurants and dishes in one transaction, never touching user tables."""
    with engine.begin() as connection:
        if truncate:
            # CASCADE removes carts and orders that reference the catalogue, by design.
            connection.execute(text("TRUNCATE TABLE dishes, restaurants CASCADE"))
        connection.execute(CITY_UPSERT, list(CITIES))
        for batch in _batched([_restaurant_params(record) for record in restaurants]):
            connection.execute(RESTAURANT_UPSERT, batch)
        for batch in _batched([_dish_params(record) for record in dishes]):
            connection.execute(DISH_UPSERT, batch)


def _sha256_of_ids(connection: Any, table: str) -> str:
    rows = connection.execute(text(f"SELECT id FROM {table} ORDER BY id")).scalars().all()
    digest = hashlib.sha256("\n".join(rows).encode("utf-8")).hexdigest()
    return digest


def verify(engine: Engine) -> dict[str, Any]:
    """Read back what the database holds and compare it with the contract."""
    with engine.connect() as connection:
        counts = {
            table: connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
            for table in ("cities", "restaurants", "dishes")
        }
        closed = connection.execute(
            text("SELECT count(*) FROM restaurants WHERE is_open = false")
        ).scalar_one()
        jain = connection.execute(
            text("SELECT count(*) FROM dishes WHERE jain_friendly = true")
        ).scalar_one()
        crossings = connection.execute(
            text("SELECT count(*) FROM restaurants WHERE crosses_midnight = true")
        ).scalar_one()
        present_injections = [
            row
            for row in connection.execute(
                text("SELECT id FROM restaurants WHERE id = ANY(:ids) ORDER BY id"),
                {"ids": list(INJECTION_IDS)},
            )
            .scalars()
            .all()
        ]
        restaurant_hash = _sha256_of_ids(connection, "restaurants")
        dish_hash = _sha256_of_ids(connection, "dishes")

    return {
        "counts": counts,
        "closed": closed,
        "jain": jain,
        "crossings": crossings,
        "injection_ids": present_injections,
        "restaurant_sha256": restaurant_hash,
        "dish_sha256": dish_hash,
    }


def print_report(report: dict[str, Any]) -> None:
    counts = report["counts"]
    print("")
    print("verification")
    print(f"  cities: {counts['cities']} (expected {len(CITIES)})")
    print(f"  restaurants: {counts['restaurants']} (expected {EXPECTED_RESTAURANTS})")
    print(f"  dishes: {counts['dishes']} (expected {EXPECTED_DISHES})")
    print(f"  restaurant id sha256: {report['restaurant_sha256']}")
    print(f"  dish id sha256: {report['dish_sha256']}")
    print(f"  restaurants with is_open=false: {report['closed']} (expected {EXPECTED_CLOSED})")
    print(
        f"  dishes with jain_friendly=true: {report['jain']} (expected {EXPECTED_JAIN_FRIENDLY})"
    )
    print(f"  restaurants crossing midnight: {report['crossings']}")
    print(f"  injection ids present: {', '.join(report['injection_ids']) or 'none'}")


def report_is_healthy(report: dict[str, Any]) -> bool:
    counts = report["counts"]
    return (
        counts["cities"] == len(CITIES)
        and counts["restaurants"] == EXPECTED_RESTAURANTS
        and counts["dishes"] == EXPECTED_DISHES
        and report["closed"] == EXPECTED_CLOSED
        and report["jain"] == EXPECTED_JAIN_FRIENDLY
        and tuple(report["injection_ids"]) == INJECTION_IDS
    )


def build_engine() -> Engine:
    """Build a synchronous psycopg 3 engine; the seed needs no async features."""
    return create_engine(get_settings().database_url)


def parse_args(argv: Iterable[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Seed the Twiggy catalogue from twiggy/dataset")
    parser.add_argument(
        "--source",
        choices=("json", "csv"),
        default="json",
        help="dataset format to read; json is authoritative, csv is the fallback",
    )
    parser.add_argument(
        "--truncate",
        action="store_true",
        help="delete existing catalogue rows first (also removes carts and orders via cascade)",
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="only read the database and print the verification block",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="allow --truncate while APP_ENV=production",
    )
    return parser.parse_args(list(argv) if argv is not None else None)


def main(argv: Iterable[str] | None = None) -> int:
    args = parse_args(argv)
    settings = get_settings()

    if args.truncate and settings.app_env == "production" and not args.force:
        print("refusing to truncate while APP_ENV=production; pass --force to override")
        return 1

    engine = build_engine()
    try:
        if not args.verify_only:
            raw_restaurants, raw_dishes = load_dataset(args.source)
            restaurants, dishes, errors = build_records(raw_restaurants, raw_dishes)
            if errors:
                print(f"dataset validation failed with {len(errors)} problem(s):")
                for error in errors[:50]:
                    print(f"  {error}")
                if len(errors) > 50:
                    print(f"  ... and {len(errors) - 50} more")
                return 1
            write_dataset(engine, restaurants, dishes, truncate=args.truncate)
            print(
                f"seeded {len(CITIES)} cities, {len(restaurants)} restaurants, "
                f"{len(dishes)} dishes"
            )
        report = verify(engine)
        print_report(report)
    finally:
        engine.dispose()

    if not report_is_healthy(report):
        print("verification failed: the database does not match the dataset contract")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
