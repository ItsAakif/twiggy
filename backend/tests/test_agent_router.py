"""The chat endpoint's deterministic layer: the decision matcher, replay, one turn.

Why these are their own tests: none of them needs the graph to behave in a particular
way. The matcher, the turn registry and the resume detection are ordinary code with
sharp edges, and they are the parts that decide whether an irreversible step is taken,
so they are tested without a model in the way.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

import pytest
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage

from app.agent.graph import pending_interrupt, session_owner_tag, thread_config
from app.agent.router import TurnRegistry, match_decision, streamed_delta

VEG_SAFE_DISH = "D0001"


def parse_sse(text: str) -> tuple[list[str], list[tuple[int, str, dict[str, Any]]]]:
    """Split a stream into its ping comments and its id/event/data triples."""
    pings: list[str] = []
    events: list[tuple[int, str, dict[str, Any]]] = []
    for block in text.split("\n\n"):
        if not block.strip():
            continue
        frame_id = 0
        event = ""
        data = ""
        for line in block.split("\n"):
            if line.startswith(": "):
                pings.append(line)
            elif line.startswith("id: "):
                frame_id = int(line[4:])
            elif line.startswith("event: "):
                event = line[7:]
            elif line.startswith("data: "):
                data = line[6:]
        if event:
            events.append((frame_id, event, json.loads(data)))
    return pings, events


def script(model: Any, *, router: list[str] | None = None, agent: list[AIMessage] | None = None) -> None:
    """Point the scripted model at the next exchange and reset its call counters."""
    model.router_replies = list(router or [])
    model.agent_replies = list(agent or [])
    model.router_calls = 0
    model.agent_calls = 0


async def collect(
    client: Any, headers: dict[str, str], body: dict[str, Any]
) -> tuple[dict[str, str], list[str], list[tuple[int, str, dict[str, Any]]]]:
    """POST one chat turn and read the whole stream."""
    async with client.stream("POST", "/api/chat/turns", json=body, headers=headers) as response:
        assert response.status_code == 200, await response.aread()
        raw = (await response.aread()).decode()
        response_headers = dict(response.headers)
    pings, events = parse_sse(raw)
    return response_headers, pings, events


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("yes", "yes"),
        ("Yes please", "yes"),
        ("ok", "yes"),
        ("Okay!", "yes"),
        ("go ahead", "yes"),
        ("confirm", "yes"),
        ("haan", "yes"),
        ("sure.", "yes"),
        ("place it", "yes"),
        ("no", "no"),
        ("No thanks", "no"),
        ("cancel", "no"),
        ("not now", "no"),
        ("nope", "no"),
        ("don't", "no"),
        ("make it two", "edit"),
        ("yes but make it two", "edit"),
        ("no, add a coke", "edit"),
        ("add another dosa", "edit"),
        ("make it two please", "edit"),
        ("", "edit"),
    ],
)
def test_match_decision_maps_only_a_bare_reply_to_a_confirmation(
    text: str, expected: str
) -> None:
    """A bare yes or no decides; anything longer is an edit and re-previews instead."""
    decision = match_decision(text)
    assert decision["decision"] == expected
    assert decision["text"] == text


def test_the_registry_replays_a_finished_turn_and_forgets_the_oldest() -> None:
    """The cache is bounded, so a long lived process cannot grow without limit."""
    registry = TurnRegistry(capacity=2)
    registry.store("owner", "s", "t1", ["one"])
    assert registry.stored("owner", "s", "t1") == ["one"]
    registry.store("owner", "s", "t2", ["two"])
    registry.store("owner", "s", "t3", ["three"])

    assert registry.stored("owner", "s", "t1") is None
    assert registry.stored("owner", "s", "t2") == ["two"]
    assert registry.stored("owner", "s", "t3") == ["three"]
    assert registry.stored("owner", "s", None) is None
    assert registry.stored("other", "s", "t3") is None, "another caller replays nothing"


def test_the_registry_allows_one_turn_per_session() -> None:
    """Two concurrent runs over one checkpoint would interleave, so the second is refused."""
    registry = TurnRegistry(capacity=4)

    assert registry.begin("s") is True
    assert registry.begin("s") is False
    assert registry.is_in_flight("s") is True

    registry.end("s")

    assert registry.is_in_flight("s") is False
    assert registry.begin("s") is True


async def test_a_retried_turn_replays_the_stored_frames(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """The same (session, client_turn_id) returns the first answer without a second run."""
    user = await eval_user(diet="veg")
    script(scripted_model, router=['{"action": "act"}'], agent=[AIMessage(content="Hello.")])
    body = {"session_id": "s-dedupe", "message": "hi", "client_turn_id": "turn-1"}

    _, _, first = await collect(client, user["headers"], body)
    calls_after_first = scripted_model.router_calls + scripted_model.agent_calls
    _, _, second = await collect(client, user["headers"], body)

    assert second == first, "the replayed stream must be identical, ids included"
    assert scripted_model.router_calls + scripted_model.agent_calls == calls_after_first
    assert first[0][1] == "run.start"
    assert first[-1][1] == "run.end"


async def test_a_second_turn_in_the_same_session_is_refused_with_409(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
) -> None:
    """One in flight turn per session, answered in the canonical error envelope."""
    user = await eval_user(diet="veg")
    registry = TurnRegistry(capacity=8)
    chat_app.state.chat_registry = registry
    assert registry.begin("s-busy") is True

    response = await client.post(
        "/api/chat/turns", json={"session_id": "s-busy", "message": "hi"}, headers=user["headers"]
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "turn_in_flight"
    registry.end("s-busy")


async def test_a_message_over_the_limit_is_rejected_before_the_stream_opens(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
) -> None:
    """A too long message is a client error with an HTTP status, not an error event."""
    user = await eval_user(diet="veg")
    limit = chat_app.state.settings.chat_max_message_chars

    response = await client.post(
        "/api/chat/turns", json={"message": "x" * (limit + 1)}, headers=user["headers"]
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_a_parked_confirmation_is_resumed_and_places_the_order(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    make_turn: Any,
    agent_graph: Any,
    scripted_model: Any,
) -> None:
    """Resume is a checkpoint fact: the next message continues the gate, it does not restart."""
    user = await eval_user(diet="veg")
    session = "s-resume"
    turn = await make_turn(user["token"], session_id=session)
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
    # Drive the first turn as the router would, so the graph parks a real confirmation.
    async for _ in agent_graph.astream(
        {"messages": [HumanMessage(content="order a masala dosa")]},
        thread_config(session, turn),
        stream_mode=["custom", "updates"],
    ):
        pass

    assert await pending_interrupt(agent_graph, session) is not None
    assert await pending_interrupt(agent_graph, "s-fresh") is None

    script(scripted_model)
    _, _, resumed = await collect(
        client, user["headers"], {"session_id": session, "message": "yes"}
    )
    _, _, fresh = await collect(
        client, user["headers"], {"session_id": "s-brand-new", "message": "hello"}
    )

    assert resumed[0][1] == "run.start"
    assert resumed[0][2]["resumed"] is True
    assert resumed[-1][2]["finish_reason"] == "order_placed"
    assert fresh[0][2]["resumed"] is False
    assert fresh[-1][2]["finish_reason"] == "answered"


async def test_an_unauthenticated_turn_is_rejected_before_the_stream(
    seeded_db: None, chat_app: Any, client: Any, mcp_session_source: None
) -> None:
    """Identity comes only from the bearer token, so a missing one is a plain 401."""
    response = await client.post("/api/chat/turns", json={"message": "hi"})

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "identity_invalid"
    assert response.headers.get("www-authenticate", "").startswith("Bearer")


async def test_another_caller_cannot_join_a_session(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """A session id belongs to its creator: a second caller gets 404, not their thread."""
    owner = await eval_user(diet="veg")
    stranger = await eval_user(diet="nonveg")
    script(scripted_model, router=['{"action": "act"}'], agent=[AIMessage(content="Hello.")])
    _, _, _ = await collect(
        client, owner["headers"], {"session_id": "s-owned", "message": "hi"}
    )

    script(scripted_model, router=['{"action": "act"}'], agent=[AIMessage(content="Hello.")])
    async with client.stream(
        "POST",
        "/api/chat/turns",
        json={"session_id": "s-owned", "message": "hi"},
        headers=stranger["headers"],
    ) as response:
        body = await response.aread()

    assert response.status_code == 404
    assert json.loads(body)["error"]["code"] == "session_not_found"


# --- Review fixes: ownership, replay safety, per run usage, matcher edges ----------
# Why these tests exist: the review found that the ownership check failed open, that a
# busy session answered a stranger with 409, that a dropped stream could re-run the graph
# and duplicate effects, and that a resumed turn reported the previous turn's usage. Each
# one is a correctness property of the deterministic layer, so none of them needs a model
# to behave in a particular way.


async def drive_turn(graph: Any, turn: Any, message: str) -> list[tuple[str, Any]]:
    """Run one turn the way the router would, and collect its custom events in order."""
    events: list[tuple[str, Any]] = []
    async for mode, chunk in graph.astream(
        {"messages": [HumanMessage(content=message)]},
        thread_config(turn.session_id, turn),
        stream_mode=["custom", "updates"],
    ):
        if mode == "custom":
            events.append((str(chunk.get("kind")), chunk.get("data")))
    return events


def add_to_cart_call(dish_id: str, call_id: str, quantity: int | None = None) -> AIMessage:
    """One scripted add_to_cart tool call, optionally setting the line quantity."""
    args: dict[str, Any] = {"dish_id": dish_id}
    if quantity is not None:
        args["set_quantity"] = quantity
    return AIMessage(
        content="",
        tool_calls=[{"name": "add_to_cart", "args": args, "id": call_id, "type": "tool_call"}],
    )


def preview_call(call_id: str) -> AIMessage:
    """One scripted preview_order tool call."""
    return AIMessage(
        content="",
        tool_calls=[{"name": "preview_order", "args": {}, "id": call_id, "type": "tool_call"}],
    )


class _UnreadableCheckpoints:
    """A graph whose checkpoint reads fail, to prove the ownership check fails closed."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner

    def astream(self, *args: Any, **kwargs: Any) -> Any:
        """Delegate the run itself, so only the checkpoint read is broken."""
        return self.inner.astream(*args, **kwargs)

    async def aget_state(self, *args: Any, **kwargs: Any) -> Any:
        """Fail the way a database outage would."""
        raise RuntimeError("the checkpoint store is unavailable")


async def wait_for_frames(
    registry: Any,
    owner: str,
    session_id: str,
    client_turn_id: str,
    *,
    timeout: float = 20.0,
) -> list[str] | None:
    """Wait until the detached run stored its frames, or give up."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        frames = registry.stored(owner, session_id, client_turn_id)
        if frames is not None:
            return frames
        await asyncio.sleep(0.02)
    return None


async def test_a_stranger_learns_nothing_from_a_busy_session(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """A busy session answers 404 to a stranger, never 409: no existence oracle.

    The ownership check runs before the in-flight claim, so a caller who guesses an id
    learns the same thing whether the session is idle, busy or absent: nothing.
    """
    owner = await eval_user(diet="veg")
    stranger = await eval_user(diet="nonveg")
    script(scripted_model, router=['{"action": "act"}'], agent=[AIMessage(content="Hello.")])
    _, _, _ = await collect(
        client, owner["headers"], {"session_id": "s-oracle", "message": "hi"}
    )

    registry = chat_app.state.chat_registry
    assert registry.begin("s-oracle") is True
    try:
        response = await client.post(
            "/api/chat/turns",
            json={"session_id": "s-oracle", "message": "hi"},
            headers=stranger["headers"],
        )
    finally:
        registry.end("s-oracle")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "session_not_found"


async def test_an_unreadable_checkpoint_refuses_the_turn(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
) -> None:
    """A failed ownership read is 503, never a silent pass into another caller's thread."""
    user = await eval_user(diet="veg")
    chat_app.state.agent_graph = _UnreadableCheckpoints(chat_app.state.agent_graph)

    response = await client.post(
        "/api/chat/turns",
        json={"session_id": "s-unreadable", "message": "hi"},
        headers=user["headers"],
    )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "chat_unavailable"


async def test_a_resumed_turn_reports_only_its_own_usage(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    make_turn: Any,
    agent_graph: Any,
    scripted_model: Any,
) -> None:
    """The second turn makes no model call, so its cost is zero and not the first turn's.

    A resumed turn restarts at the confirmation gate, so load_profile never runs and the
    checkpoint still holds the earlier totals. Reporting those would double count cost in
    every later eval, so the stream totals are accumulated per run.
    """
    user = await eval_user(diet="veg")
    session = "s-usage-resume"
    turn = await make_turn(user["token"], session_id=session)
    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[
            add_to_cart_call(VEG_SAFE_DISH, "c1"),
            preview_call("c2"),
            AIMessage(content="Total INR 343. Shall I place it?"),
        ],
    )
    await drive_turn(agent_graph, turn, "order a masala dosa")
    parked = await pending_interrupt(agent_graph, session)
    assert parked is not None

    script(scripted_model)
    _, _, second = await collect(
        client, user["headers"], {"session_id": session, "message": "yes"}
    )

    assert second[0][2]["resumed"] is True
    assert [event for _, event, _ in second if event == "usage"] == []
    end = second[-1][2]
    assert end["finish_reason"] == "order_placed"
    assert end["usage"]["input_tokens"] == 0
    assert end["usage"]["output_tokens"] == 0
    assert end["usage"]["total_tokens"] == 0
    assert end["usage"]["cost_usd"] == 0.0
    assert end["usage"]["model"] == chat_app.state.settings.llm_model
    assert end["tool_call_count"] == 1, "one place_order call this run"


async def test_a_dropped_stream_is_finished_server_side_and_replayed_on_retry(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
    make_turn: Any,
    agent_graph: Any,
) -> None:
    """A dropped connection cannot duplicate a human message or a cart line.

    The run is produced in its own task, so closing the response leaves it running: it
    finishes, keeps its frames, and the retry with the same client_turn_id replays them
    instead of running the graph a second time.
    """
    user = await eval_user(diet="veg")
    session = "s-drop"
    body = {
        "session_id": session,
        "message": "add a masala dosa",
        "client_turn_id": "drop-1",
    }
    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[add_to_cart_call(VEG_SAFE_DISH, "c1"), AIMessage(content="Added a masala dosa.")],
    )
    scripted_model.delay_seconds = 0.05

    async with client.stream(
        "POST", "/api/chat/turns", json=body, headers=user["headers"]
    ) as response:
        assert response.status_code == 200
        async for _chunk in response.aiter_raw():
            break

    turn = await make_turn(user["token"], session_id=session)
    owner = session_owner_tag(turn.account, session, chat_app.state.settings)
    frames = await wait_for_frames(chat_app.state.chat_registry, owner, session, "drop-1")
    assert frames, "the run must finish after the client walks away"
    assert "event: run.end" in frames[-1], "the detached run wrote its whole answer"

    scripted_model.delay_seconds = 0.0
    calls_before_retry = scripted_model.router_calls + scripted_model.agent_calls
    _, _, retried = await collect(client, user["headers"], body)
    replayed_names = [event for _, event, _ in parse_sse("".join(frames))[1]]

    assert [event for _, event, _ in retried] == replayed_names
    assert scripted_model.router_calls + scripted_model.agent_calls == calls_before_retry

    snapshot = await agent_graph.aget_state(thread_config(session))
    values = snapshot.values
    humans = [
        message
        for message in values["messages"]
        if isinstance(message, HumanMessage) and message.content == "add a masala dosa"
    ]
    assert len(humans) == 1, "a retry must not append the human message twice"
    lines = (values.get("cart") or {}).get("items") or []
    assert sum(int(line["quantity"]) for line in lines) == 1, "no duplicated cart line"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ha", "edit"),
        ("ha?", "edit"),
        ("han", "edit"),
        ("haan", "yes"),
        ("haan ji", "edit"),
        ("yes thank you", "yes"),
        ("thank you", "edit"),
        ("ok bhai", "yes"),
        ("yes please change to two", "edit"),
    ],
)
def test_the_matcher_edges_never_read_a_hesitation_as_a_confirmation(
    text: str, expected: str
) -> None:
    """Hindi hesitations are edits, and a two word suffix is recognised as one.

    A misread in the yes direction spends a confirmation, so the safe direction is the
    one the ambiguous phrases fall to.
    """
    assert match_decision(text)["decision"] == expected


# --- What may become a transcript delta -------------------------------------------


@pytest.mark.parametrize(
    ("node", "message", "expected"),
    [
        ("agent", AIMessageChunk(content="Sweet Corner has"), "Sweet Corner has"),
        ("agent", AIMessage(content="Sweet Corner has"), "Sweet Corner has"),
        ("clarify", AIMessage(content="Which restaurant?"), "Which restaurant?"),
        ("router", AIMessage(content='{"action": "act"}'), ""),
        (
            "agent",
            ToolMessage(content='{"ok": true, "dishes": []}', tool_call_id="call_1"),
            "",
        ),
        ("load_profile", AIMessage(content="internal note"), ""),
    ],
)
def test_only_a_speaking_node_can_write_a_delta(
    node: str, message: Any, expected: str
) -> None:
    """The router and the tool loop must never reach the transcript.

    Why a unit test as well as a stream test: this pins the two conditions (the producing
    node and the message type) that a live run proved were missing, and it does so without
    a database, so a regression fails in milliseconds with a precise name.
    """
    chunk = (message, {"langgraph_node": node})

    assert streamed_delta(chunk) == expected


def test_a_chunk_without_metadata_is_not_a_delta() -> None:
    """An unexpected stream shape is silence, never a guess."""
    assert streamed_delta(AIMessage(content="text")) == ""
    assert streamed_delta(("not a tuple pair",)) == ""
    assert streamed_delta((AIMessage(content="text"), "metadata")) == ""
