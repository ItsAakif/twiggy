"""Daily model-call counting for the free-tier usage meter.

Why this module: the app shows how many free-tier calls are left for the day,
and that number must be real. Every provider request the agent makes is
counted here, retries included, one row per UTC day, so the count survives a
server restart. The provider's own reset timezone is not pinned, so the day
boundary is UTC and the health answer presents the tally as this deployment's
own count, not the provider console's remaining quota.

Counting must never break a turn: count_calls swallows and logs failures.
Graph nodes call count_calls without a session (its own transaction, committed
here); tests pass the rolled-back fixture session or patch the graph-level
import, so no test ever writes to the development database.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import async_session_maker
from app.core.logging import get_logger
from app.core.models import LlmDailyCall

logger = get_logger(__name__)


def today_utc() -> dt.date:
    """The UTC day the counter keys on; the provider reset timezone is unpinned."""
    return dt.datetime.now(dt.timezone.utc).date()


async def _upsert_calls(session: AsyncSession, day: dt.date, count: int) -> None:
    stmt = pg_insert(LlmDailyCall).values(day=day, calls=count)
    stmt = stmt.on_conflict_do_update(
        index_elements=[LlmDailyCall.day],
        set_={"calls": LlmDailyCall.calls + count},
    )
    await session.execute(stmt)


async def count_calls(
    count: int,
    session: AsyncSession | None = None,
    day: dt.date | None = None,
) -> None:
    """Add ``count`` provider requests to one day's row; never raises.

    Graph nodes call this without a session, so the write commits in its own
    transaction. Tests pass the rolled-back fixture session and an explicit
    day. A failed count is logged and dropped, never raised into a turn.
    """
    if count <= 0:
        return
    target = day or today_utc()
    try:
        if session is not None:
            await _upsert_calls(session, target, count)
            return
        async with async_session_maker() as own:
            await _upsert_calls(own, target, count)
            await own.commit()
    except Exception:  # noqa: BLE001 - counting must never break a turn
        logger.warning("llm_quota.count_failed", extra={"count": count})


async def calls_on(session: AsyncSession, day: dt.date) -> int:
    """Read the counted calls for one day; zero when no row exists yet."""
    result = await session.execute(
        select(LlmDailyCall.calls).where(LlmDailyCall.day == day)
    )
    return int(result.scalar_one_or_none() or 0)
