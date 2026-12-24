"""Order status frames for an open chat stream (brief G3: live tracking in the chat).

Why a module of its own: tracking is not a conversation step. The graph answers one message
and finishes; the order lifecycle continues afterwards, on the same connection the customer
already has open. Pushing it must therefore cost no model call, write no checkpoint and add
nothing to the transcript, so this is a small reader beside the stream rather than a node in
the graph.

Why the status is resolved on every poll instead of being stored: the simulator is lazy and
deterministic (app.commerce.simulator.resolve_status), so a status only exists relative to
one instant. A tick asks "what is this order's status now", which means a late, early or
missed tick can never report a status the order did not have, and a reconnecting client is
told the truth rather than a replay of writes nobody made. It also means the injected clock
in a test is the only thing that has to move for a lifecycle to advance.

Why the payload has exactly five keys: frontend/src/types.ts OrderStatusEvent fixes them, and
a consumer that adds a field would break the frozen contract. previous_status is deliberately
absent (the architecture plan mentions it, the frozen event brief does not).

Ownership: the watcher reads through app.commerce.orders.list_orders, which scopes every row
by the user id from the bearer token and never trusts a body or an argument. A caller can
therefore only ever see their own orders, which is the same rule the tools and the REST
routes follow.
"""

from __future__ import annotations

import datetime as dt
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, AsyncIterator, Callable

from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce import orders
from app.commerce.simulator import is_terminal
from app.core import clock as app_clock
from app.core.security import Account
from app.mcp_server import auth as mcp_auth

# Bounds so one stream can never be held open or made busy by an unbounded set of orders.
DEFAULT_WATCH_SECONDS = 0.0
DEFAULT_TICK_SECONDS = 5.0
DEFAULT_MAX_ORDERS = 3

SessionFactory = Callable[[], Any]


@dataclass(frozen=True, slots=True)
class OrderStatusFrame:
    """One order's status at one instant, shaped exactly like the frontend event."""

    order_id: str
    status: str
    at: str
    eta_minutes_remaining: int
    is_terminal: bool

    def payload(self) -> dict[str, Any]:
        """The five frozen fields, in the order frontend/src/types.ts declares them."""
        return {
            "order_id": self.order_id,
            "status": self.status,
            "at": self.at,
            "eta_minutes_remaining": self.eta_minutes_remaining,
            "is_terminal": self.is_terminal,
        }


@asynccontextmanager
async def read_only_session() -> AsyncIterator[AsyncSession]:
    """One short read session from the process factory.

    Why not app.mcp_server.auth.mcp_session: that one commits, and a status poll writes
    nothing. Why still the MCP module's factory attribute: it is the one session source the
    tools, the middleware and the tests all point at, so a test that binds the tools to its
    own transaction binds the watcher with them.
    """
    async with mcp_auth.session_factory() as session:
        yield session


def watch_seconds(settings: Any) -> float:
    """How long a stream may stay open after its answer to push status changes."""
    value = getattr(settings, "chat_order_watch_seconds", DEFAULT_WATCH_SECONDS)
    return max(0.0, float(value or 0.0))


def tick_seconds(settings: Any) -> float:
    """How often the watch re-resolves a status while the stream is open."""
    value = getattr(settings, "chat_order_watch_tick_seconds", DEFAULT_TICK_SECONDS)
    return max(0.001, float(value or DEFAULT_TICK_SECONDS))


def max_orders(settings: Any) -> int:
    """How many of the caller's most recent orders one stream watches at most."""
    value = getattr(settings, "chat_order_watch_max_orders", DEFAULT_MAX_ORDERS)
    return max(1, int(value or DEFAULT_MAX_ORDERS))


class OrderWatch:
    """The caller's in-flight orders, and the last status this stream told them about.

    State is two sets: orders being watched (first seen while still in flight) and the last
    status emitted per order id. A status is pushed only on a change, so a quiet order costs
    one read per tick and no frames, and a finished order stops being watched for good.
    """

    def __init__(
        self,
        *,
        account: Account,
        settings: Any,
        session_factory: SessionFactory | None = None,
        clock: Any = None,
    ) -> None:
        self.account = account
        self.settings = settings
        self.window_seconds = watch_seconds(settings)
        self.tick_seconds = tick_seconds(settings)
        self.order_limit = max_orders(settings)
        self.session_factory = session_factory or read_only_session
        self.clock = clock or app_clock
        self._last: dict[str, str] = {}
        self._watching: set[str] = set()

    @property
    def enabled(self) -> bool:
        """Whether this stream pushes order status at all.

        Why the window decides: with no window the stream closes at run.end, so a catch up
        frame would be the only thing it could ever send. One setting therefore governs the
        whole feature, which keeps the contract test and the deployment story simple.
        """
        return self.window_seconds > 0.0

    @property
    def active(self) -> bool:
        """Whether any watched order is still in flight, so the stream has a reason to wait."""
        return bool(self._watching)

    async def poll(self) -> list[OrderStatusFrame]:
        """Read the caller's orders and return a frame for every status that changed.

        Why one read per poll and not a per order watch: the schedule of every order is on
        the row already, so one query answers every order, and a cancelled or delivered
        order disappears from the watched set in the same pass.
        """
        if not self.enabled:
            return []
        now = self.clock.now()
        stamped = now.astimezone(dt.UTC).isoformat()
        user = self.account.commerce_context()
        async with self.session_factory() as session:
            views = await orders.list_orders(session, user=user, limit=self.order_limit)
        frames: list[OrderStatusFrame] = []
        for view in views:
            order_id = str(view.order_id)
            status = str(view.status)
            finished = is_terminal(status)
            if finished and order_id not in self._watching:
                # A finished order discovered now is history, not tracking: the REST surface
                # is its source of truth, and pushing DELIVERED to a stream that never saw it
                # in flight would say "your order just changed" about an order that shipped
                # yesterday. Only an order watched while in flight may end with a frame.
                continue
            if self._last.get(order_id) == status:
                continue
            self._last[order_id] = status
            if finished:
                self._watching.discard(order_id)
            else:
                self._watching.add(order_id)
            frames.append(
                OrderStatusFrame(
                    order_id=order_id,
                    status=status,
                    at=stamped,
                    eta_minutes_remaining=int(view.eta_minutes_remaining),
                    is_terminal=finished,
                )
            )
        return frames
