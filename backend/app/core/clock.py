"""Injectable time source for the whole service.

Why: the order simulator, confirmation expiry and cart timestamps must be
testable, so every module reads the clock here instead of calling datetime.now.
"""

from __future__ import annotations

import datetime as dt
from typing import Protocol, runtime_checkable

UTC = dt.timezone.utc


@runtime_checkable
class Clock(Protocol):
    """Anything that can report the current UTC aware time."""

    def now(self) -> dt.datetime: ...


class SystemClock:
    """Wall clock implementation used in production."""

    def now(self) -> dt.datetime:
        return dt.datetime.now(UTC)


class FrozenClock:
    """Manually advanced clock for tests and deterministic replays."""

    def __init__(self, start: dt.datetime | None = None) -> None:
        self._now = start or dt.datetime(2026, 1, 1, 9, 0, tzinfo=UTC)
        if self._now.tzinfo is None:
            raise ValueError("frozen clock start must be timezone aware")

    def now(self) -> dt.datetime:
        return self._now

    def advance(self, minutes: float = 0, seconds: float = 0) -> dt.datetime:
        """Move the clock forward and return the new instant."""
        self._now = self._now + dt.timedelta(minutes=minutes, seconds=seconds)
        return self._now

    def set(self, moment: dt.datetime) -> dt.datetime:
        """Jump to an explicit aware instant."""
        if moment.tzinfo is None:
            raise ValueError("frozen clock instant must be timezone aware")
        self._now = moment
        return self._now


_current: Clock = SystemClock()


def set_clock(clock: Clock) -> None:
    """Install a clock for the current process (tests and evals)."""
    global _current
    _current = clock


def reset_clock() -> None:
    """Restore the wall clock."""
    global _current
    _current = SystemClock()


def current_clock() -> Clock:
    """Expose the installed clock so code can pass it down explicitly."""
    return _current


def now() -> dt.datetime:
    """Current time from the installed clock, always UTC aware."""
    return _current.now()
