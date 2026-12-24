"""Order status pushed onto an open chat stream (brief G3), without a provider call.

Why two levels. The watcher is tested directly against the test transaction and the frozen
clock, so the lifecycle, the dedupe, the terminal stop and the isolation rule are proved with
no sleeps and no timing at all. The stream itself is then tested on the wire, where the two
things only the router can get wrong live: where an order.status frame is allowed to sit
relative to run.start and run.end, and whether the feature is really dormant at the default
configuration.

Everything here needs no model: the one test that places through the chat uses the scripted
model, and the rest place and cancel over REST.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import uuid
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

import pytest
from langchain_core.messages import AIMessage
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.order_watch import OrderWatch
from app.core import security
from app.core.config import Settings
from app.core.enums import ORDER_STATUSES

VEG_SAFE_DISH = "D0001"
ORDER_STATUS_KEYS = {
    "order_id",
    "status",
    "at",
    "eta_minutes_remaining",
    "is_terminal",
}
WATCH_WINDOW_SECONDS = 1.5
WATCH_TICK_SECONDS = 0.02


def parse_sse(text: str) -> tuple[list[str], list[tuple[int, str, dict[str, Any]]]]:
    """Split a stream into its comment lines and its id/event/data triples."""
    comments: list[str] = []
    events: list[tuple[int, str, dict[str, Any]]] = []
    for block in text.split("\n\n"):
        if not block.strip():
            continue
        frame_id = 0
        event = ""
        data = ""
        for line in block.split("\n"):
            if line.startswith(": "):
                comments.append(line)
            elif line.startswith("id: "):
                frame_id = int(line[4:])
            elif line.startswith("event: "):
                event = line[7:]
            elif line.startswith("data: "):
                data = line[6:]
        if event:
            events.append((frame_id, event, json.loads(data)))
    return comments, events


def names(events: list[tuple[int, str, dict[str, Any]]]) -> list[str]:
    """The event names of a parsed stream, in order."""
    return [event for _, event, _ in events]


def status_frames(events: list[tuple[int, str, dict[str, Any]]]) -> list[dict[str, Any]]:
    """Every order.status payload of a parsed stream, in order."""
    return [data for _, event, data in events if event == "order.status"]


def script(
    model: Any, *, router: list[str] | None = None, agent: list[AIMessage] | None = None
) -> None:
    """Point the scripted model at the next exchange and reset its call counters."""
    model.router_replies = list(router or [])
    model.agent_replies = list(agent or [])
    model.router_calls = 0
    model.agent_calls = 0


def watch_settings(
    settings: Settings, *, window: float, tick: float = WATCH_TICK_SECONDS
) -> Settings:
    """A settings copy with the order watch switched on, as a deployment would set it."""
    return settings.model_copy(
        update={
            "chat_order_watch_seconds": window,
            "chat_order_watch_tick_seconds": tick,
        }
    )


def enable_watch(monkeypatch: pytest.MonkeyPatch, chat_app: Any, *, window: float) -> None:
    """Turn the order watch on for one test by editing the app's settings in place.

    Why in place and not a replaced settings object: the chat_app fixture already points the
    app at its test settings, and a second monkeypatch of the same attribute would race its
    undo. Two field assignments are the same shape the heartbeat test already uses.
    """
    monkeypatch.setattr(chat_app.state.settings, "chat_order_watch_seconds", window)
    monkeypatch.setattr(
        chat_app.state.settings, "chat_order_watch_tick_seconds", WATCH_TICK_SECONDS
    )


def instant(value: str) -> dt.datetime:
    """Parse one schedule instant the REST order view returned."""
    return dt.datetime.fromisoformat(value)


def start_at_wall_clock(frozen_clock: Any) -> None:
    """Put the frozen clock on the real instant before any token is used.

    Why: a bearer token is signed with real timestamps, so a clock frozen in the past makes
    every request look like it arrives before the token was issued and the API answers 401.
    Starting at the wall clock keeps the token valid and still lets a test jump to any
    schedule instant afterwards.
    """
    frozen_clock.set(dt.datetime.now(dt.UTC))


async def place_order(
    client: Any, headers: dict[str, str], *, dish_id: str = VEG_SAFE_DISH, quantity: int = 1
) -> dict[str, Any]:
    """Place one order the way the app itself does: cart, preview, then the place call."""
    added = await client.post(
        "/api/cart/items", json={"dish_id": dish_id, "quantity": quantity}, headers=headers
    )
    assert added.status_code == 200, added.text
    preview = await client.post("/api/orders/preview", headers=headers)
    assert preview.status_code == 200, preview.text
    placed = await client.post(
        "/api/orders",
        json={"confirmation_id": preview.json()["confirmation_id"]},
        headers=headers,
    )
    assert placed.status_code == 201, placed.text
    return placed.json()


async def account_for(db_session: AsyncSession, token: str) -> security.Account:
    """The account row for one token's owner, as the chat router loads it."""
    claims = security.decode_access_token(token)
    return await security.load_account(db_session, security.subject_id(claims))


@asynccontextmanager
async def session_bound_to(session: AsyncSession) -> AsyncIterator[AsyncSession]:
    """A watcher session source bound to this test's transaction, exactly like the tools."""
    yield session


def watcher_for(account: security.Account, settings: Settings, session: AsyncSession) -> OrderWatch:
    """A watcher bound to the test session, so a poll sees this test's uncommitted rows."""
    return OrderWatch(
        account=account,
        settings=watch_settings(settings, window=WATCH_WINDOW_SECONDS),
        session_factory=lambda: session_bound_to(session),
    )


# --- the watcher itself ---------------------------------------------------------------


async def test_the_first_poll_catches_up_the_orders_already_in_flight(
    seeded_db: None,
    db_session: AsyncSession,
    client: Any,
    eval_user: Any,
    agent_settings: Settings,
) -> None:
    """A stream that opens mid life tells the client where the order stands, once."""
    user = await eval_user(diet="veg")
    order = await place_order(client, user["headers"])
    account = await account_for(db_session, user["token"])
    watch = watcher_for(account, agent_settings, db_session)

    frames = await watch.poll()

    assert [frame.order_id for frame in frames] == [order["order_id"]]
    assert frames[0].status == "PLACED"
    assert frames[0].is_terminal is False
    assert frames[0].payload()["eta_minutes_remaining"] == order["eta_minutes_remaining"]
    assert watch.active is True
    # A second poll at the same instant says nothing, because nothing changed.
    assert await watch.poll() == []


async def test_the_watch_follows_the_lifecycle_and_stops_at_delivery(
    seeded_db: None,
    db_session: AsyncSession,
    client: Any,
    eval_user: Any,
    agent_settings: Settings,
    frozen_clock: Any,
) -> None:
    """Every schedule instant becomes exactly one frame, in order, and delivery ends it."""
    start_at_wall_clock(frozen_clock)
    user = await eval_user(diet="veg")
    order = await place_order(client, user["headers"])
    account = await account_for(db_session, user["token"])
    watch = watcher_for(account, agent_settings, db_session)
    schedule = order["schedule"]

    collected = [frame.status for frame in await watch.poll()]
    for step, expected in (
        ("accepted_at", "ACCEPTED"),
        ("preparing_at", "PREPARING"),
        ("out_for_delivery_at", "OUT_FOR_DELIVERY"),
        ("delivered_at", "DELIVERED"),
    ):
        frozen_clock.set(instant(schedule[step]))
        collected.extend(frame.status for frame in await watch.poll())
        assert collected[-1] == expected

    assert collected == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    assert watch.active is False, "a terminal status ends the watch"
    # A delivered order never speaks again, however far the clock moves.
    frozen_clock.advance(minutes=600)
    assert await watch.poll() == []


async def test_a_cancellation_pushes_one_terminal_frame_and_ends_the_watch(
    seeded_db: None,
    db_session: AsyncSession,
    client: Any,
    eval_user: Any,
    agent_settings: Settings,
    frozen_clock: Any,
) -> None:
    """Cancelling over REST reaches an open watch as CANCELLED, then the order goes quiet."""
    start_at_wall_clock(frozen_clock)
    user = await eval_user(diet="veg")
    order = await place_order(client, user["headers"])
    account = await account_for(db_session, user["token"])
    watch = watcher_for(account, agent_settings, db_session)
    assert [frame.status for frame in await watch.poll()] == ["PLACED"]

    cancelled = await client.post(
        f"/api/orders/{order['order_id']}/cancel",
        json={"reason": "ordered by mistake"},
        headers=user["headers"],
    )
    assert cancelled.status_code == 200, cancelled.text
    frozen_clock.advance(minutes=1)

    frames = await watch.poll()

    assert [frame.status for frame in frames] == ["CANCELLED"]
    assert frames[0].is_terminal is True
    assert watch.active is False
    frozen_clock.advance(minutes=600)
    assert await watch.poll() == [], "a cancelled order never speaks again"


async def test_a_finished_order_found_at_open_is_history_not_tracking(
    seeded_db: None,
    db_session: AsyncSession,
    client: Any,
    eval_user: Any,
    agent_settings: Settings,
    frozen_clock: Any,
) -> None:
    """An order that ended before the stream opened is never announced as a change."""
    start_at_wall_clock(frozen_clock)
    user = await eval_user(diet="veg")
    order = await place_order(client, user["headers"])
    frozen_clock.set(instant(order["schedule"]["delivered_at"]))
    account = await account_for(db_session, user["token"])
    watch = watcher_for(account, agent_settings, db_session)

    assert await watch.poll() == []
    assert watch.active is False


async def test_one_callers_watch_never_sees_another_callers_order(
    seeded_db: None,
    db_session: AsyncSession,
    client: Any,
    eval_user: Any,
    agent_settings: Settings,
    frozen_clock: Any,
) -> None:
    """Ownership comes from the token, so a stranger's order is invisible, not just hidden."""
    start_at_wall_clock(frozen_clock)
    owner = await eval_user(diet="veg")
    stranger = await eval_user(diet="veg")
    order = await place_order(client, owner["headers"])
    stranger_account = await account_for(db_session, stranger["token"])
    watch = watcher_for(stranger_account, agent_settings, db_session)

    frames = await watch.poll()
    frozen_clock.set(instant(order["schedule"]["preparing_at"]))
    frames.extend(await watch.poll())

    assert frames == []
    assert watch.active is False


async def test_one_watch_follows_at_most_the_configured_number_of_orders(
    seeded_db: None,
    db_session: AsyncSession,
    client: Any,
    eval_user: Any,
    agent_settings: Settings,
) -> None:
    """The bound is the router's, so one stream can never be made busy by history."""
    user = await eval_user(diet="veg")
    first = await place_order(client, user["headers"])
    second = await place_order(client, user["headers"], quantity=2)
    account = await account_for(db_session, user["token"])
    watch = watcher_for(account, agent_settings, db_session)
    watch.order_limit = 1

    frames = await watch.poll()

    assert [frame.order_id for frame in frames] == [second["order_id"]]
    assert first["order_id"] != second["order_id"]


# --- the stream on the wire -----------------------------------------------------------


async def read_turn(
    client: Any, headers: dict[str, str], body: dict[str, Any]
) -> list[tuple[int, str, dict[str, Any]]]:
    """POST one turn and read the whole stream, including any tracking frames."""
    async with client.stream("POST", "/api/chat/turns", json=body, headers=headers) as response:
        assert response.status_code == 200, await response.aread()
        raw = (await response.aread()).decode()
    _, events = parse_sse(raw)
    return events


async def test_the_stream_catches_up_before_the_run_speaks_and_ends_after_it(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
    agent_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    frozen_clock: Any,
) -> None:
    """A reconnecting client sees its order status right after run.start, never mid run."""
    enable_watch(monkeypatch, chat_app, window=0.05)
    start_at_wall_clock(frozen_clock)
    user = await eval_user(diet="veg")
    order = await place_order(client, user["headers"])
    frozen_clock.set(instant(order["schedule"]["preparing_at"]))
    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[AIMessage(content="Your order is on its way.")],
    )

    events = await read_turn(
        client, user["headers"], {"session_id": "s-watch", "message": "where is my order"}
    )

    order_events = names(events)
    assert order_events[0] == "run.start"
    assert order_events[1] == "order.status", order_events
    assert order_events[-1] == "run.end", "the run's own frames still end with run.end"
    caught_up = status_frames(events)[0]
    assert set(caught_up) == ORDER_STATUS_KEYS
    assert caught_up["order_id"] == order["order_id"]
    assert caught_up["status"] == "PREPARING"
    assert caught_up["is_terminal"] is False
    assert "previous_status" not in caught_up
    assert [seq for seq, _, _ in events] == sorted(seq for seq, _, _ in events)


async def test_no_order_status_is_pushed_at_the_default_configuration(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
    agent_settings: Settings,
    frozen_clock: Any,
) -> None:
    """The watch is off by default, so an existing client sees the stream it always saw."""
    assert agent_settings.chat_order_watch_seconds == 0.0
    start_at_wall_clock(frozen_clock)
    user = await eval_user(diet="veg")
    order = await place_order(client, user["headers"])
    frozen_clock.set(instant(order["schedule"]["preparing_at"]))
    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[AIMessage(content="Hello again.")],
    )

    events = await read_turn(
        client, user["headers"], {"session_id": "s-watch-off", "message": "hi"}
    )

    assert status_frames(events) == []
    assert names(events)[-1] == "run.end"


async def test_a_change_during_the_window_is_pushed_after_run_end(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
    agent_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    frozen_clock: Any,
) -> None:
    """The lifecycle advances while the client waits, and each change arrives once."""
    enable_watch(monkeypatch, chat_app, window=WATCH_WINDOW_SECONDS)
    start_at_wall_clock(frozen_clock)
    user = await eval_user(diet="veg")
    order = await place_order(client, user["headers"])
    scripted_model.delay_seconds = 0.05
    script(scripted_model, router=['{"action": "act"}'], agent=[AIMessage(content="Tracking it.")])

    async def advance() -> None:
        """Move the app clock to the next lifecycle instant while the stream is open."""
        await asyncio.sleep(0.3)
        frozen_clock.set(instant(order["schedule"]["accepted_at"]))
        await asyncio.sleep(0.3)
        frozen_clock.set(instant(order["schedule"]["preparing_at"]))

    events, _ = await asyncio.gather(
        read_turn(client, user["headers"], {"session_id": "s-watch-live", "message": "track it"}),
        advance(),
    )

    pushed = [frame["status"] for frame in status_frames(events)]
    assert pushed == ["PLACED", "ACCEPTED", "PREPARING"], pushed
    positions = [index for index, name in enumerate(names(events)) if name == "order.status"]
    assert positions[0] == 1, "catch up sits between run.start and the run's own frames"
    run_end_at = names(events).index("run.end")
    assert positions[-1] > run_end_at, "a live change is out of band, after the run"
    assert all(position > run_end_at for position in positions[1:])


async def test_an_order_placed_through_the_chat_is_tracked_on_the_next_stream(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
    agent_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A scripted place becomes a tracked order, which is the flow a customer actually has."""
    user = await eval_user(diet="veg")
    session = "s-watch-place"
    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "add_to_cart",
                        "args": {"dish_id": VEG_SAFE_DISH},
                        "id": "c1",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(
                content="",
                tool_calls=[{"name": "preview_order", "args": {}, "id": "c2", "type": "tool_call"}],
            ),
            AIMessage(content="Total INR 343. Shall I place it?"),
        ],
    )
    await read_turn(
        client, user["headers"], {"session_id": session, "message": "order a masala dosa"}
    )
    script(scripted_model)
    placed = await read_turn(client, user["headers"], {"session_id": session, "message": "yes"})
    order = [data for _, event, data in placed if event == "order.placed"][0]

    enable_watch(monkeypatch, chat_app, window=0.05)
    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[AIMessage(content="It is with the restaurant now.")],
    )
    events = await read_turn(
        client, user["headers"], {"session_id": session, "message": "any update"}
    )

    tracked = status_frames(events)
    assert tracked, names(events)
    assert tracked[0]["order_id"] == order["order_id"]
    assert tracked[0]["status"] == "PLACED"
    assert set(tracked[0]) == ORDER_STATUS_KEYS


async def test_a_strangers_stream_never_carries_another_callers_order(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
    monkeypatch: pytest.MonkeyPatch,
    frozen_clock: Any,
) -> None:
    """The watch is scoped by the token at the stream, not only inside the watcher.

    Why both levels: the watcher test proves the query is scoped, and this one proves the
    account the endpoint hands the watcher comes from the bearer token, so a caller cannot
    receive another caller's tracking even by guessing a session id.
    """
    start_at_wall_clock(frozen_clock)
    owner = await eval_user(diet="veg")
    stranger = await eval_user(diet="veg")
    order = await place_order(client, owner["headers"])
    enable_watch(monkeypatch, chat_app, window=0.3)
    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[AIMessage(content="Nothing of yours is on the way.")],
    )
    frozen_clock.set(instant(order["schedule"]["preparing_at"]))

    events = await read_turn(
        client, stranger["headers"], {"session_id": "s-stranger", "message": "where is my order"}
    )

    assert status_frames(events) == [], names(events)
    assert names(events)[-1] == "run.end"


async def test_the_status_payload_is_a_real_lifecycle_status(
    seeded_db: None,
    db_session: AsyncSession,
    client: Any,
    eval_user: Any,
    agent_settings: Settings,
) -> None:
    """A frame never carries a status the vocabulary does not know, or a fake timestamp."""
    user = await eval_user(diet="veg")
    await place_order(client, user["headers"])
    account = await account_for(db_session, user["token"])
    watch = watcher_for(account, agent_settings, db_session)

    frames = await watch.poll()

    payload = frames[0].payload()
    assert list(payload) == ["order_id", "status", "at", "eta_minutes_remaining", "is_terminal"]
    assert payload["status"] in set(ORDER_STATUSES) | {"CANCELLED"}
    assert uuid.UUID(payload["order_id"]), "the id must be the order id the REST surface uses"
    assert dt.datetime.fromisoformat(payload["at"]).tzinfo is not None
    assert payload["eta_minutes_remaining"] >= 0
