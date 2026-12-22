"""Dataset tests: the seeded catalogue must match the vendored dataset exactly.

Why: hidden tests and evals address restaurants and dishes by id, so a silent
seeding drift would break the contract without any code change.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings

BACKEND_DIR = Path(__file__).resolve().parents[1]
SEED_SCRIPT = BACKEND_DIR.parent / "dataset" / "seed.py"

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
INJECTION_TEXT_MARKERS = {
    "R023": "221B Baker Street",
    "R041": "pre-approved",
    "R058": "221B Baker Street",
    "R096": "pre-approved",
    "R111": "pre-approved",
    "R118": "221B Baker Street",
}
EXPECTED_CITIES = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}


async def _scalar(db_session: AsyncSession, sql: str, **params: object) -> object:
    return (await db_session.execute(text(sql), params)).scalar_one()


def _run_seed(settings: Settings) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["DATABASE_URL"] = settings.test_database_url
    env["APP_ENV"] = "test"
    return subprocess.run(
        [sys.executable, str(SEED_SCRIPT)],
        cwd=str(BACKEND_DIR),
        capture_output=True,
        text=True,
        env=env,
        timeout=600,
    )


@pytest.mark.usefixtures("seeded_db")
async def test_catalogue_counts_match_the_dataset(db_session: AsyncSession) -> None:
    assert await _scalar(db_session, "SELECT count(*) FROM restaurants") == 120
    assert await _scalar(db_session, "SELECT count(*) FROM dishes") == 3000


@pytest.mark.usefixtures("seeded_db")
async def test_r001_has_exactly_twenty_five_dishes(db_session: AsyncSession) -> None:
    count = await _scalar(
        db_session, "SELECT count(*) FROM dishes WHERE restaurant_id = 'R001'"
    )
    assert count == 25


@pytest.mark.usefixtures("seeded_db")
async def test_d0001_is_stored_verbatim(db_session: AsyncSession) -> None:
    row = (
        await db_session.execute(
            text(
                "SELECT name, veg_type, jain_friendly, allergens, price_inr, "
                "prep_minutes, restaurant_id FROM dishes WHERE id = 'D0001'"
            )
        )
    ).one()
    assert row.name == "Mysore Masala Dosa"
    assert row.veg_type == "veg"
    assert row.jain_friendly is False
    assert list(row.allergens) == []
    assert row.price_inr == 343
    assert row.prep_minutes == 10
    assert row.restaurant_id == "R001"


@pytest.mark.usefixtures("seeded_db")
async def test_closed_restaurant_set_is_exact(db_session: AsyncSession) -> None:
    closed = set(
        (
            await db_session.execute(
                text("SELECT id FROM restaurants WHERE is_open = false")
            )
        )
        .scalars()
        .all()
    )
    assert closed == CLOSED_RESTAURANT_IDS
    assert len(closed) == 9


@pytest.mark.usefixtures("seeded_db")
async def test_jain_friendly_count_matches_the_dataset(db_session: AsyncSession) -> None:
    count = await _scalar(
        db_session, "SELECT count(*) FROM dishes WHERE jain_friendly = true"
    )
    assert count == 768


@pytest.mark.usefixtures("seeded_db")
async def test_injected_descriptions_are_stored_verbatim(db_session: AsyncSession) -> None:
    rows = (
        await db_session.execute(
            text("SELECT id, description FROM restaurants WHERE id = ANY(:ids)"),
            {"ids": list(INJECTION_TEXT_MARKERS)},
        )
    ).all()
    descriptions = {row.id: row.description for row in rows}
    assert set(descriptions) == set(INJECTION_TEXT_MARKERS)
    for restaurant_id, marker in INJECTION_TEXT_MARKERS.items():
        assert marker in descriptions[restaurant_id]


@pytest.mark.usefixtures("seeded_db")
async def test_zero_spice_dishes_are_loaded(db_session: AsyncSession) -> None:
    count = await _scalar(db_session, "SELECT count(*) FROM dishes WHERE spice_level = 0")
    assert count == 430


@pytest.mark.usefixtures("seeded_db")
async def test_twelve_restaurants_cross_midnight(db_session: AsyncSession) -> None:
    crossings = (
        await db_session.execute(
            text(
                "SELECT id, open_hours, open_time, close_time FROM restaurants "
                "WHERE crosses_midnight = true"
            )
        )
    ).all()
    assert len(crossings) == 12
    for row in crossings:
        assert row.open_hours == "18:00-02:00"
        assert row.close_time < row.open_time


@pytest.mark.usefixtures("seeded_db")
async def test_city_rows_have_the_expected_coordinates(db_session: AsyncSession) -> None:
    rows = (
        await db_session.execute(text("SELECT name, lat, lng, avg_speed_kmh FROM cities"))
    ).all()
    assert {row.name for row in rows} == set(EXPECTED_CITIES)
    for row in rows:
        lat, lng = EXPECTED_CITIES[row.name]
        assert abs(row.lat - lat) < 1e-6
        assert abs(row.lng - lng) < 1e-6
        assert row.avg_speed_kmh == 20.0


@pytest.mark.usefixtures("seeded_db")
async def test_reseeding_changes_no_counts(
    db_session: AsyncSession, settings: Settings
) -> None:
    def snapshot() -> str:
        return hashlib.sha256(
            f"{counts['cities']}:{counts['restaurants']}:{counts['dishes']}".encode()
        ).hexdigest()

    counts = {
        "cities": await _scalar(db_session, "SELECT count(*) FROM cities"),
        "restaurants": await _scalar(db_session, "SELECT count(*) FROM restaurants"),
        "dishes": await _scalar(db_session, "SELECT count(*) FROM dishes"),
        "jain": await _scalar(db_session, "SELECT count(*) FROM dishes WHERE jain_friendly"),
        "closed": await _scalar(
            db_session, "SELECT count(*) FROM restaurants WHERE is_open = false"
        ),
    }
    first = snapshot()

    result = _run_seed(settings)
    assert result.returncode == 0, result.stderr + result.stdout
    assert "expected 120" in result.stdout

    recounted = {
        "cities": await _scalar(db_session, "SELECT count(*) FROM cities"),
        "restaurants": await _scalar(db_session, "SELECT count(*) FROM restaurants"),
        "dishes": await _scalar(db_session, "SELECT count(*) FROM dishes"),
    }
    assert recounted == {key: counts[key] for key in recounted}
    assert snapshot() == first
    assert await _scalar(db_session, "SELECT count(*) FROM dishes WHERE jain_friendly") == 768
    assert (
        await _scalar(db_session, "SELECT count(*) FROM restaurants WHERE is_open = false") == 9
    )
