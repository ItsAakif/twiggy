"""The stream contract: ordering, framing, pairing and the confirmation gate on the wire.

Why these tests read raw text: the frontend, the proxy and the browser all see bytes, so
the assertions are about frames (id, event, data), headers and comments rather than about
Python objects. A regression in header casing or in an event name is exactly the kind of
breakage a typed test would miss.

Everything here runs against the real app with the scripted model and the real tools on
the test database, so the sequence below is the sequence a customer would receive.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

VEG_SAFE_DISH = "D0001"
VEG_DISH_PRICE_INR = 343
OVER_2000_QUANTITY = 6
CART_LINE_FIELDS = {
    "dish_id",
    "name",
    "veg_type",
    "jain_friendly",
    "allergens",
    "quantity",
    "unit_price_inr",
    "line_total_inr",
}
RUN_END_USAGE_FIELDS = {
    "input_tokens",
    "output_tokens",
    "total_tokens",
    "cost_usd",
    "model",
    "provider",
}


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


def script(model: Any, *, router: list[str] | None = None, agent: list[AIMessage] | None = None) -> None:
    """Point the scripted model at the next exchange and reset its call counters."""
    model.router_replies = list(router or [])
    model.agent_replies = list(agent or [])
    model.router_calls = 0
    model.agent_calls = 0


def names(events: list[tuple[int, str, dict[str, Any]]]) -> list[str]:
    return [event for _, event, _ in events]


def payload_of(events: list[tuple[int, str, dict[str, Any]]], name: str) -> dict[str, Any]:
    found = [data for _, event, data in events if event == name]
    assert found, f"no {name} event in {names(events)}"
    return found[-1]


async def stream_turn(
    client: Any, headers: dict[str, str], body: dict[str, Any]
) -> tuple[dict[str, str], str, list[tuple[int, str, dict[str, Any]]]]:
    """POST one turn, read the whole stream, and return headers, raw text and events."""
    async with client.stream("POST", "/api/chat/turns", json=body, headers=headers) as response:
        assert response.status_code == 200, await response.aread()
        raw = (await response.aread()).decode()
        response_headers = dict(response.headers)
    _, events = parse_sse(raw)
    return response_headers, raw, events


async def test_the_stream_starts_with_the_required_framing(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """Headers, the retry hint, a heartbeat and monotonic ids are the transport contract."""
    user = await eval_user(diet="veg")
    script(scripted_model, router=['{"action": "act"}'], agent=[AIMessage(content="Hello.")])

    headers, raw, events = await stream_turn(
        client, user["headers"], {"session_id": "s-frame", "message": "hi"}
    )

    assert headers["content-type"] == "text/event-stream; charset=utf-8"
    assert headers["cache-control"] == "no-cache, no-transform"
    assert headers["connection"] == "keep-alive"
    assert headers["x-accel-buffering"] == "no"
    assert raw.startswith("retry: 3000\n\n"), raw[:40]
    assert ": ping" in raw, "the stream is kept alive with a comment line"
    assert events[0][1] == "run.start"
    assert events[-1][1] == "run.end"
    assert [frame for frame, _, _ in events] == list(range(1, len(events) + 1))
    start = events[0][2]
    assert start["run_id"] == start["turn_id"]
    assert start["session_id"] == "s-frame"
    assert start["resumed"] is False
    assert start["ts"]


async def test_an_answer_streams_as_deltas_then_one_end(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """Model tokens arrive as message.delta and are closed by one message.end."""
    user = await eval_user(diet="veg")
    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[AIMessage(content="R001 has a masala dosa for INR 343.")],
    )

    _, _, events = await stream_turn(
        client, user["headers"], {"session_id": "s-delta", "message": "hi"}
    )

    deltas = [data for _, event, data in events if event == "message.delta"]
    assert deltas, "the answer must stream"
    assert {delta["message_id"] for delta in deltas} == {deltas[0]["message_id"]}
    assert [delta["seq"] for delta in deltas] == list(range(1, len(deltas) + 1))
    assert "".join(delta["delta"] for delta in deltas) == "R001 has a masala dosa for INR 343."
    ended = payload_of(events, "message.end")
    assert ended["content"] == "R001 has a masala dosa for INR 343."
    assert ended["finish_reason"] == "stop"
    assert ended["message_id"] == deltas[0]["message_id"]
    assert payload_of(events, "run.end")["message_id"] == ended["message_id"]


async def test_a_cart_change_pairs_its_trace_and_updates_the_cart_after_the_call(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """tool.start and tool.end pair by id, and cart.updated follows the causing tool.end."""
    user = await eval_user(diet="veg")
    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "add_to_cart",
                        "args": {"dish_id": VEG_SAFE_DISH, "quantity": 1},
                        "id": "c1",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(content="Added one masala dosa."),
        ],
    )

    _, _, events = await stream_turn(
        client, user["headers"], {"session_id": "s-cart", "message": "add a masala dosa"}
    )

    order = names(events)
    started = payload_of(events, "tool.start")
    ended = payload_of(events, "tool.end")
    assert started["tool_call_id"] == ended["tool_call_id"]
    assert started["name"] == "add_to_cart"
    # The validated arguments carry the schema defaults, so compare what matters.
    assert started["args"]["dish_id"] == VEG_SAFE_DISH
    assert started["args"]["quantity"] == 1
    assert ended["status"] == "ok"
    assert ended["summary"]
    assert isinstance(ended["duration_ms"], int)
    cart = payload_of(events, "cart.updated")
    assert cart["cause"] == "add"
    assert cart["cart"]["total_inr"] == VEG_DISH_PRICE_INR
    assert cart["cart"]["items"][0]["quantity"] == 1
    assert order.index("tool.end") < order.index("cart.updated")
    assert payload_of(events, "run.end")["tool_call_count"] == 1


async def test_a_clarification_carries_one_question_and_its_options(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """The clarify event is the frozen shape, and it appears exactly once."""
    user = await eval_user(diet="veg")
    script(
        scripted_model,
        router=[
            json.dumps(
                {
                    "action": "clarify",
                    "reason": "cuisine is open",
                    "question": "Which cuisine should I look at?",
                    "options": ["South Indian", "Chinese", "Desserts"],
                }
            )
        ],
    )

    _, _, events = await stream_turn(
        client, user["headers"], {"session_id": "s-clarify", "message": "order something"}
    )

    clarifications = [data for _, event, data in events if event == "clarify"]
    assert len(clarifications) == 1
    clarify = clarifications[0]
    assert clarify["question"] == "Which cuisine should I look at?"
    assert clarify["allow_free_text"] is True
    assert clarify["question_id"].startswith("q_")
    assert len(clarify["options"]) == 3
    for option in clarify["options"]:
        assert set(option) == {"id", "label", "value"}
        assert option["id"].startswith(clarify["question_id"])
    assert payload_of(events, "run.end")["finish_reason"] == "clarify"


async def test_the_confirmation_card_carries_exact_money_fields_then_the_order_places(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """confirm.request precedes order.placed and uses one *_inr money vocabulary."""
    user = await eval_user(diet="veg")
    session = "s-confirm"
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

    _, _, first = await stream_turn(
        client, user["headers"], {"session_id": session, "message": "order a masala dosa"}
    )

    assert "order.placed" not in names(first)
    confirmation = payload_of(first, "confirm.request")
    assert set(confirmation) >= {
        "confirmation_id",
        "items",
        "item_count",
        "subtotal_inr",
        "delivery_fee_inr",
        "total_inr",
        "currency",
        "eta_minutes",
        "over_2000",
        "requires_ack",
        "expires_at",
        "restaurant_id",
        "restaurant_name",
        "warnings",
    }
    assert confirmation["currency"] == "INR"
    assert confirmation["total_inr"] == VEG_DISH_PRICE_INR
    assert confirmation["subtotal_inr"] == VEG_DISH_PRICE_INR
    assert confirmation["delivery_fee_inr"] == 0
    assert confirmation["item_count"] == 1
    assert confirmation["over_2000"] is False
    assert confirmation["requires_ack"] is False
    assert confirmation["restaurant_name"]
    assert confirmation["eta_minutes"] > 0
    assert set(confirmation["items"][0]) == CART_LINE_FIELDS
    assert "subtotal" not in confirmation, "one money vocabulary only"
    assert payload_of(first, "run.end")["finish_reason"] == "awaiting_confirmation"

    script(scripted_model)
    _, _, second = await stream_turn(
        client, user["headers"], {"session_id": session, "message": "yes"}
    )

    assert second[0][2]["resumed"] is True
    placed = payload_of(second, "order.placed")
    assert placed["status"] == "PLACED"
    assert placed["total_inr"] == VEG_DISH_PRICE_INR
    assert placed["currency"] == "INR"
    assert placed["tracking_url"] is None
    assert placed["estimated_delivery_at"]
    assert placed["eta_minutes"] > 0
    assert payload_of(second, "run.end")["finish_reason"] == "order_placed"


async def test_a_decline_is_acknowledged_in_prose_on_the_stream(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """Saying no to a card must answer in prose, never in silence.

    The confirm node writes the acknowledgment for the customer, so confirm belongs
    to the speaking nodes; without it the card would hide and no text would arrive.
    """
    user = await eval_user(diet="veg")
    session = "s-decline"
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

    _, _, first = await stream_turn(
        client, user["headers"], {"session_id": session, "message": "order a masala dosa"}
    )
    assert payload_of(first, "run.end")["finish_reason"] == "awaiting_confirmation"

    script(scripted_model)
    _, _, second = await stream_turn(
        client, user["headers"], {"session_id": session, "message": "no"}
    )

    assert "order.placed" not in names(second)
    said = [
        str(data.get("content") or data.get("delta") or "")
        for _, event, data in second
        if event in ("message.delta", "message.end")
    ]
    assert any("have not placed the order" in text for text in said), (
        f"the decline acknowledgment must reach the transcript, got {names(second)}"
    )
    assert payload_of(second, "run.end")["finish_reason"] == "answered"


async def test_an_order_above_2000_asks_twice_and_emits_requires_ack(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """The first yes re-asks with requires_ack; only the second yes places the order."""
    user = await eval_user(diet="veg")
    session = "s-over-limit"
    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "add_to_cart",
                        "args": {"dish_id": VEG_SAFE_DISH, "set_quantity": OVER_2000_QUANTITY},
                        "id": "c1",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(
                content="",
                tool_calls=[{"name": "preview_order", "args": {}, "id": "c2", "type": "tool_call"}],
            ),
            AIMessage(content="That is above INR 2000. Confirm again if you want it."),
        ],
    )

    _, _, first = await stream_turn(
        client, user["headers"], {"session_id": session, "message": "order six of those"}
    )
    confirmation = payload_of(first, "confirm.request")
    assert confirmation["over_2000"] is True
    assert confirmation["requires_ack"] is True
    assert confirmation["total_inr"] == VEG_DISH_PRICE_INR * OVER_2000_QUANTITY
    assert payload_of(first, "run.end")["finish_reason"] == "awaiting_confirmation"

    script(scripted_model)
    _, _, second = await stream_turn(
        client, user["headers"], {"session_id": session, "message": "yes"}
    )

    assert "order.placed" not in names(second)
    re_asked = payload_of(second, "confirm.request")
    assert re_asked["requires_ack"] is True
    assert re_asked["over_limit_round"] is True
    assert payload_of(second, "run.end")["finish_reason"] == "awaiting_confirmation"

    _, _, third = await stream_turn(
        client, user["headers"], {"session_id": session, "message": "yes"}
    )

    assert payload_of(third, "order.placed")["total_inr"] == (
        VEG_DISH_PRICE_INR * OVER_2000_QUANTITY
    )
    assert payload_of(third, "run.end")["finish_reason"] == "order_placed"


async def test_a_retried_turn_is_answered_from_the_remembered_frames(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """client_turn_id makes a retry idempotent, which is what makes a retry safe."""
    user = await eval_user(diet="veg")
    script(scripted_model, router=['{"action": "act"}'], agent=[AIMessage(content="Hi.")])
    body = {"session_id": "s-retry", "message": "hello", "client_turn_id": "c-1"}

    _, _, first = await stream_turn(client, user["headers"], body)
    calls = scripted_model.router_calls + scripted_model.agent_calls
    _, _, second = await stream_turn(client, user["headers"], body)

    assert second == first
    assert scripted_model.router_calls + scripted_model.agent_calls == calls


async def test_usage_events_and_the_run_end_totals_have_the_frozen_shapes(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """Per call usage carries three numbers; run.end carries the all required object."""
    user = await eval_user(diet="veg")
    script(scripted_model, router=['{"action": "act"}'], agent=[AIMessage(content="Hi.")])

    _, _, events = await stream_turn(
        client, user["headers"], {"session_id": "s-usage", "message": "hello"}
    )

    usage_events = [data for _, event, data in events if event == "usage"]
    assert len(usage_events) == 2, "one for the router call and one for the answer"
    for usage in usage_events:
        assert set(usage) == {"input_tokens", "output_tokens", "cost_usd"}
        assert usage["cost_usd"] >= 0
    total = payload_of(events, "run.end")["usage"]
    assert set(total) == RUN_END_USAGE_FIELDS
    assert total["input_tokens"] == sum(usage["input_tokens"] for usage in usage_events)
    assert total["output_tokens"] == sum(usage["output_tokens"] for usage in usage_events)
    assert total["total_tokens"] == total["input_tokens"] + total["output_tokens"]
    assert total["cost_usd"] > 0
    assert total["model"] == "gemini-3.5-flash-lite"
    assert total["provider"] == "gemini"


async def test_the_heartbeat_fires_while_the_turn_is_idle(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A slow turn still proves liveness: the stream pings at least every interval."""
    user = await eval_user(diet="veg")
    monkeypatch.setattr(chat_app.state.settings, "chat_ping_seconds", 0.02)
    scripted_model.delay_seconds = 0.15
    script(scripted_model, router=['{"action": "act"}'], agent=[AIMessage(content="Hi.")])

    _, raw, events = await stream_turn(
        client, user["headers"], {"session_id": "s-ping", "message": "hello"}
    )

    comments, _ = parse_sse(raw)
    assert len(comments) >= 2, raw[:200]
    assert all(comment == ": ping" for comment in comments)
    assert events[-1][1] == "run.end"


async def test_an_unconfigured_model_reports_an_error_event_then_ends_the_run(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """After the stream opens a failure is an event plus run.end, never a broken stream."""

    user = await eval_user(diet="veg")
    scripted_model.failure_message = "GEMINI_API_KEY is not configured, so the agent cannot reply"

    _, _, events = await stream_turn(
        client, user["headers"], {"session_id": "s-error", "message": "hello"}
    )

    error = payload_of(events, "error")
    assert error["code"] == "llm_unavailable"
    assert "GEMINI_API_KEY" in error["message"]
    assert error["retryable"] is True
    assert events[-1][1] == "run.end"
    assert events[-1][2]["finish_reason"] == "error"


async def test_an_unauthenticated_turn_never_opens_a_stream(
    seeded_db: None, chat_app: Any, client: Any, mcp_session_source: None
) -> None:
    """A missing token is an HTTP 401 with the canonical envelope, not an event."""
    response = await client.post("/api/chat/turns", json={"message": "hello"})

    assert response.status_code == 401
    assert response.headers["content-type"].startswith("application/json")
    assert response.json()["error"]["code"] == "identity_invalid"


# --- Review fixes: placed cart, read only traces, honest retries --------------------


def cart_updates(events: list[tuple[int, str, dict[str, Any]]]) -> list[dict[str, Any]]:
    """Every cart.updated payload, in order."""
    return [data for _, event, data in events if event == "cart.updated"]


async def test_a_placed_order_sends_the_fresh_empty_cart_after_the_order(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """After order.placed the panel must show an empty cart, not the one it approved.

    The order result carries no cart, so the place node reads the fresh cart the server
    opened and sends it as cart.updated with cause "placed". The event comes after
    order.placed because the milestone closes the confirmation card first, and the
    committed frontend applies cart.updated independently of the order event.
    """
    user = await eval_user(diet="veg")
    session = "s-placed-cart"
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
    _, _, first = await stream_turn(
        client, user["headers"], {"session_id": session, "message": "order a masala dosa"}
    )
    assert payload_of(first, "confirm.request")["total_inr"] == VEG_DISH_PRICE_INR

    script(scripted_model)
    _, _, second = await stream_turn(
        client, user["headers"], {"session_id": session, "message": "yes"}
    )

    ordered = names(second)
    placed_at = ordered.index("order.placed")
    cart_at = [index for index, name in enumerate(ordered) if name == "cart.updated"]
    assert cart_at, f"no cart.updated after the order: {ordered}"
    assert max(cart_at) > placed_at, "the empty cart follows the order event"
    placed_cart = second[max(cart_at)][2]
    assert placed_cart["cause"] == "placed"
    assert placed_cart["cart"]["is_empty"] is True
    assert placed_cart["cart"]["items"] == []
    assert placed_cart["cart"]["item_count"] == 0
    assert placed_cart["cart"]["total_inr"] == 0


async def test_a_read_only_cart_tool_never_claims_a_cart_change(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """view_cart reports no cart.updated: a read that claimed "add" would mislead the panel."""
    user = await eval_user(diet="veg")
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
                tool_calls=[{"name": "view_cart", "args": {}, "id": "c2", "type": "tool_call"}],
            ),
            AIMessage(content="One masala dosa in your cart."),
        ],
    )

    _, _, events = await stream_turn(
        client, user["headers"], {"session_id": "s-read-cart", "message": "what is in my cart"}
    )

    causes = [update["cause"] for update in cart_updates(events)]
    assert causes == ["add"], f"only the mutation reports a change: {causes}"
    read_positions = [
        index
        for index, (_, event, data) in enumerate(events)
        if event == "tool.end" and data["name"] == "view_cart"
    ]
    assert read_positions, "the read still appears in the trace"


async def test_a_transient_provider_failure_is_retried_and_counted(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A 429 style failure is retried with backoff, counted, and never hidden.

    The retry has to show up in the cost log, otherwise a rate limited eval run looks
    cheaper and calmer than it was.
    """
    from app.agent.graph import thread_config

    user = await eval_user(diet="veg")
    monkeypatch.setattr(chat_app.state.settings, "llm_retry_base_seconds", 0.0)
    scripted_model.failure_message = "429 rate limited"
    scripted_model.failure_kind = "transient"
    scripted_model.fail_times = 1
    script(scripted_model, router=['{"action": "act"}'], agent=[AIMessage(content="Hello.")])

    _, _, events = await stream_turn(
        client, user["headers"], {"session_id": "s-retry-provider", "message": "hello"}
    )

    assert "error" not in names(events)
    assert events[-1][2]["finish_reason"] == "answered"
    assert scripted_model.failures_used == 1, "exactly one retry was needed"

    snapshot = await chat_app.state.agent_graph.aget_state(thread_config("s-retry-provider"))
    usage_log = snapshot.values["usage_log"]
    assert usage_log[0]["node"] == "router"
    assert usage_log[0]["retries"] == 1, usage_log[0]
    assert usage_log[1]["retries"] == 0
    usage_events = [data for _, event, data in events if event == "usage"]
    assert len(usage_events) == 2


async def test_an_exhausted_retry_budget_ends_the_turn_honestly(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When every attempt fails the turn reports an error instead of a made up answer."""
    user = await eval_user(diet="veg")
    monkeypatch.setattr(chat_app.state.settings, "llm_retry_base_seconds", 0.0)
    scripted_model.failure_message = "503 provider unavailable"
    scripted_model.failure_kind = "transient"
    scripted_model.fail_times = 0
    script(scripted_model, router=['{"action": "act"}'], agent=[AIMessage(content="Hello.")])

    _, _, events = await stream_turn(
        client, user["headers"], {"session_id": "s-retry-exhausted", "message": "hello"}
    )

    assert scripted_model.failures_used == chat_app.state.settings.llm_max_attempts
    error = payload_of(events, "error")
    assert error["retryable"] is True
    assert set(error) == {"code", "message", "retryable"}
    assert "message.end" not in names(events), "no fabricated answer"
    assert events[-1][1] == "run.end"
    assert events[-1][2]["finish_reason"] == "error"


# --- The transcript carries only what the customer asked for ------------------------


async def test_delta_text_is_exactly_the_answer_and_never_the_router_json(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """The deltas must spell the assistant's answer and nothing else.

    Why this is separate from the framing test: a live run showed the router's structured
    output and a raw tool result arriving as message.delta, because stream_mode "messages"
    covers every chat model call in the graph. The committed frontend appends each delta
    verbatim, so the only assertion that catches that leak is about the CONTENT of the
    concatenated deltas.
    """
    answer = "R001 has a masala dosa for INR 343."
    user = await eval_user(diet="veg")
    script(scripted_model, router=['{"action": "act"}'], agent=[AIMessage(content=answer)])

    _, _, events = await stream_turn(
        client, user["headers"], {"session_id": "s-delta-content", "message": "hi"}
    )

    deltas = [data for _, event, data in events if event == "message.delta"]
    assert deltas, "the answer must stream"
    assert "".join(delta["delta"] for delta in deltas) == answer
    leaked = [delta["delta"] for delta in deltas if '"action"' in delta["delta"]]
    assert not leaked, "the router's structured output is not a transcript message"
    assert payload_of(events, "message.end")["content"] == answer


async def test_a_tool_call_never_streams_its_result_payload(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """A tool result is data the model reads, never text the customer sees.

    langchain's function calling loop yields the ToolMessage into the message stream, so a
    real run streamed the whole search payload, fences included. With a tool call in the
    flow the deltas must still read as the answer alone.
    """
    answer = "Added one masala dosa to your cart."
    user = await eval_user(diet="veg")
    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "add_to_cart",
                        "args": {"dish_id": VEG_SAFE_DISH, "quantity": 1},
                        "id": "c1",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(content=answer),
        ],
    )

    _, _, events = await stream_turn(
        client, user["headers"], {"session_id": "s-delta-tool", "message": "add a masala dosa"}
    )

    deltas = [data for _, event, data in events if event == "message.delta"]
    streamed = "".join(delta["delta"] for delta in deltas)
    assert deltas, "the answer must stream"
    assert streamed == answer
    for marker in ('"ok"', '"dish_id"', '"tool_call_id"', "<untrusted_tool_data>"):
        assert marker not in streamed, f"the tool payload leaked into the transcript: {marker}"
    assert [event for _, event, _ in events].count("message.end") == 1


async def test_a_streamed_answer_arrives_in_several_frames_and_still_reads_as_one_message(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """The chunked shape a real provider produces must still spell only the answer.

    Why this mirrors the live run: the leak appeared when the model streamed token groups
    and langchain's function calling loop fed the tool result back, so the frames carry one
    id, increasing seq numbers and the answer text, and nothing else.
    """
    answer = "Sweet Corner 85 has a Masala Dosa for INR 272 with a 25 minute ETA."
    user = await eval_user(diet="veg")
    scripted_model.stream_pieces = 4
    script(scripted_model, router=['{"action": "act"}'], agent=[AIMessage(content=answer)])

    _, _, events = await stream_turn(
        client, user["headers"], {"session_id": "s-delta-chunks", "message": "find a dosa"}
    )

    deltas = [data for _, event, data in events if event == "message.delta"]
    assert len(deltas) >= 2, "the answer must arrive in more than one frame"
    assert {delta["message_id"] for delta in deltas} == {deltas[0]["message_id"]}
    assert [delta["seq"] for delta in deltas] == list(range(1, len(deltas) + 1))
    assert "".join(delta["delta"] for delta in deltas) == answer
    assert all('"action"' not in delta["delta"] for delta in deltas)
    ended = payload_of(events, "message.end")
    assert ended["content"] == answer
    assert ended["message_id"] == deltas[0]["message_id"]
    assert names(events).count("message.end") == 1


async def test_a_streamed_turn_with_a_tool_call_keeps_the_payload_out_of_the_frames(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """Streaming plus a tool call is the exact live shape that leaked the tool result."""
    answer = "Added one masala dosa. Total is INR 343."
    user = await eval_user(diet="veg")
    scripted_model.stream_pieces = 2
    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "add_to_cart",
                        "args": {"dish_id": VEG_SAFE_DISH, "quantity": 1},
                        "id": "c1",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(content=answer),
        ],
    )

    _, _, events = await stream_turn(
        client, user["headers"], {"session_id": "s-delta-chunks-tool", "message": "add a dosa"}
    )

    streamed = "".join(data["delta"] for _, event, data in events if event == "message.delta")
    assert streamed == answer
    for marker in ('"ok"', '"dish_id"', '"cart"', "<untrusted_tool_data>"):
        assert marker not in streamed, f"the tool payload leaked into the transcript: {marker}"
    assert names(events).count("message.end") == 1
    assert payload_of(events, "run.end")["finish_reason"] == "answered"


async def test_the_message_stream_carries_the_hazard_and_the_filter_drops_it(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
    agent_graph: Any,
    make_turn: Any,
) -> None:
    """The live leak reproduced at graph level, and the filter that closes it.

    Why assert on the raw stream as well as on the frames: a real run showed the router's
    structured output and the whole search payload arriving in stream_mode "messages". This
    test pins that the hazard exists in our own graph (a router chunk, and a ToolMessage
    carrying the tool payload) and that the delta filter keeps both out of the transcript,
    which is the pair of facts a future refactor could break silently.
    """
    from app.agent.graph import thread_config
    from app.agent.router import streamed_delta

    answer = "Sweet Corner 85 has a dosa for INR 272."
    user = await eval_user(diet="veg")
    turn = await make_turn(user["token"], session_id="s-stream-shape")
    scripted_model.stream_pieces = 2
    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "search_restaurants",
                        "args": {"query": "masala dosa"},
                        "id": "c1",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(content=answer),
        ],
    )

    chunks: list[tuple[Any, dict[str, Any]]] = []
    async for _mode, chunk in agent_graph.astream(
        {"messages": [HumanMessage(content="find a masala dosa")]},
        thread_config("s-stream-shape", turn),
        stream_mode=["messages"],
    ):
        chunks.append(chunk)

    nodes = {str((metadata or {}).get("langgraph_node")) for _, metadata in chunks}
    assert "router" in nodes, "the router's structured output does reach the message stream"
    tool_payloads = [
        str(message.content) for message, _ in chunks if isinstance(message, ToolMessage)
    ]
    assert tool_payloads, "the tool result reaches the message stream too"
    assert '"restaurants"' in tool_payloads[0]

    streamed = "".join(streamed_delta(chunk) for chunk in chunks)
    assert streamed == answer
    assert '"action"' not in streamed
    assert '"restaurants"' not in streamed


# --- One closed message per text, and plain text in its content --------------------
# Why these tests exist: a live run with the real model produced (defect 3) a message.end
# whose content was a Python repr of the provider's content blocks, internal thought
# signature included, and (defect 4) the same node-authored text twice, once as a delta
# that no message.end ever closed, which the client renders as a bubble stuck pending.


def opened_and_closed(
    events: list[tuple[int, str, dict[str, Any]]],
) -> tuple[dict[str, list[str]], dict[str, str]]:
    """Collect the deltas per message id and the content each id was closed with."""
    deltas: dict[str, list[str]] = {}
    ends: dict[str, str] = {}
    for _, event, data in events:
        if event == "message.delta":
            deltas.setdefault(data["message_id"], []).append(data["delta"])
        elif event == "message.end":
            assert data["message_id"] not in ends, "a message is closed exactly once"
            ends[data["message_id"]] = data["content"]
    return deltas, ends


def assert_every_message_is_closed(events: list[tuple[int, str, dict[str, Any]]]) -> dict[str, str]:
    """No orphan delta, and the end of a message repeats its deltas exactly."""
    deltas, ends = opened_and_closed(events)
    assert set(deltas) <= set(ends), (
        f"an unclosed delta leaves a pending bubble: {sorted(set(deltas) - set(ends))}"
    )
    for identity, parts in deltas.items():
        assert "".join(parts) == ends[identity], (
            "the client overwrites the transcript with the end content, so it must be the "
            f"whole text for {identity}"
        )
    return ends


async def test_a_message_end_carries_plain_text_when_the_model_returns_blocks(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """Block content becomes text, and the provider's extras never reach a frame.

    The live model answered with a list of blocks (text plus a thought signature) and the
    old code stringified the list, so the transcript showed a Python repr with the internal
    signature in it. Here the scripted model answers in that same shape.
    """
    answer = "Sweet Corner 85 has a Masala Dosa for INR 272 with a 25 minute ETA."
    user = await eval_user(diet="veg")
    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[
            AIMessage(
                content=[
                    {
                        "type": "text",
                        "text": answer,
                        "index": 0,
                        "extras": {"signature": "EqQBCqEBAinternalSignature"},
                    }
                ]
            )
        ],
    )

    _, _, events = await stream_turn(
        client, user["headers"], {"session_id": "s-block-content", "message": "find a dosa"}
    )

    ends = assert_every_message_is_closed(events)
    ended = payload_of(events, "message.end")
    assert ended["content"] == answer
    assert "Signature" not in ended["content"]
    for marker in ("[{", "'type'", "extras", "signature", "EqQB"):
        assert marker not in ended["content"], f"a repr of the blocks reached the client: {marker}"
    assert len(ends) == 1, "one answer, one message"
    assert list(ends.values()) == [answer]


async def test_a_reasoning_block_is_not_read_out_loud(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """A thought block beside the visible text stays internal.

    Why: providers return reasoning blocks in the same list, and they carry wording the
    customer was never meant to read. Only text blocks become frames.
    """
    user = await eval_user(diet="veg")
    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[
            AIMessage(
                content=[
                    {"type": "thought", "thought": "the customer is hungry and in a hurry"},
                    {"type": "text", "text": "Sweet Corner 85 has a Masala Dosa for INR 272."},
                ]
            )
        ],
    )

    _, _, events = await stream_turn(
        client, user["headers"], {"session_id": "s-thought-block", "message": "find a dosa"}
    )

    ended = payload_of(events, "message.end")
    assert ended["content"] == "Sweet Corner 85 has a Masala Dosa for INR 272."
    streamed = "".join(data["delta"] for _, event, data in events if event == "message.delta")
    assert "hungry" not in streamed, "a thought block is not read out loud"
    assert streamed == "Sweet Corner 85 has a Masala Dosa for INR 272."


async def test_a_node_authored_message_arrives_once_and_is_closed(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """The placed order text is one message: one id, closed, and never a second bubble.

    The message stream also carries the message the place node appended, so emitting the
    same text again from the node update produced a duplicate with an unclosed id.
    """
    user = await eval_user(diet="veg")
    session = "s-one-bubble"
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
    await stream_turn(
        client, user["headers"], {"session_id": session, "message": "order a masala dosa"}
    )

    script(scripted_model)
    _, _, placed = await stream_turn(
        client, user["headers"], {"session_id": session, "message": "yes"}
    )

    ends = assert_every_message_is_closed(placed)
    order_text = [content for content in ends.values() if "Order placed" in content]
    assert len(order_text) == 1, f"the order sentence was written {len(order_text)} times"
    carriers = [
        data["message_id"]
        for _, event, data in placed
        if event in ("message.delta", "message.end")
        and "Order placed" in str(data.get("delta") or data.get("content") or "")
    ]
    assert len(set(carriers)) == 1, "one message per text, so one id"
    assert payload_of(placed, "run.end")["message_id"] in ends


async def test_a_decline_acknowledgment_is_one_closed_message(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """The confirm node's prose is one message, closed, with one id."""
    user = await eval_user(diet="veg")
    session = "s-one-bubble-decline"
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
    await stream_turn(
        client, user["headers"], {"session_id": session, "message": "order a masala dosa"}
    )

    script(scripted_model)
    _, _, declined = await stream_turn(
        client, user["headers"], {"session_id": session, "message": "no"}
    )

    ends = assert_every_message_is_closed(declined)
    acknowledgments = [content for content in ends.values() if "have not placed" in content]
    assert len(acknowledgments) == 1
    carriers = {
        data["message_id"]
        for _, event, data in declined
        if event in ("message.delta", "message.end")
        and "have not placed" in str(data.get("delta") or data.get("content") or "")
    }
    assert len(carriers) == 1, f"the acknowledgment must be one message, saw {carriers}"


async def test_two_speaking_messages_in_one_turn_keep_their_own_identities(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """Two answers in one turn are two closed messages, never crossed ids.

    A turn can speak twice (text before a tool call, then the answer), and the client keys
    its bubbles by message id, so each message must keep its own deltas and its own end.
    """
    first = "Let me look that up."
    second = "Added one masala dosa to your cart."
    user = await eval_user(diet="veg")
    scripted_model.stream_pieces = 2
    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[
            AIMessage(
                content=first,
                tool_calls=[
                    {
                        "name": "add_to_cart",
                        "args": {"dish_id": VEG_SAFE_DISH},
                        "id": "c1",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(content=second),
        ],
    )

    _, _, events = await stream_turn(
        client, user["headers"], {"session_id": "s-two-messages", "message": "add a dosa"}
    )

    ends = assert_every_message_is_closed(events)
    assert sorted(ends.values()) == sorted([first, second])
    assert len({data["message_id"] for _, event, data in events if event == "message.end"}) == 2
