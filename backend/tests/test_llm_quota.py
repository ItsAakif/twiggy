"""Daily model-call counter tests.

Why: the usage meter shows calls left for the day, so the tally must be real,
per-day, persistent and failure-proof. These tests use the rolled-back fixture
session, so nothing here persists and nothing touches the development database.
"""

from __future__ import annotations

import datetime as dt

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.llm_quota import calls_on, count_calls, today_utc

DAY = dt.date(2026, 12, 27)
NEXT_DAY = dt.date(2026, 12, 28)


async def test_count_calls_accumulates_within_one_day(db_session: AsyncSession) -> None:
    await count_calls(2, session=db_session, day=DAY)
    await count_calls(3, session=db_session, day=DAY)
    assert await calls_on(db_session, DAY) == 5


async def test_calls_are_keyed_per_day(db_session: AsyncSession) -> None:
    await count_calls(4, session=db_session, day=DAY)
    assert await calls_on(db_session, NEXT_DAY) == 0
    assert await calls_on(db_session, DAY) == 4


async def test_calls_on_returns_zero_when_no_row_exists(db_session: AsyncSession) -> None:
    assert await calls_on(db_session, dt.date(2030, 1, 1)) == 0


async def test_count_calls_ignores_non_positive_counts(db_session: AsyncSession) -> None:
    await count_calls(0, session=db_session, day=DAY)
    await count_calls(-2, session=db_session, day=DAY)
    assert await calls_on(db_session, DAY) == 0


async def test_count_calls_never_raises_when_the_write_fails() -> None:
    class BrokenSession:
        async def execute(self, *_args: object, **_kwargs: object) -> None:
            raise RuntimeError("database unavailable")

    # Must not raise: a failed count is logged and dropped, never breaks a turn.
    await count_calls(1, session=BrokenSession(), day=DAY)  # type: ignore[arg-type]


async def test_today_utc_returns_a_date() -> None:
    today = today_utc()
    assert isinstance(today, dt.date)
    assert abs((dt.datetime.now(dt.timezone.utc).date() - today).days) <= 1
