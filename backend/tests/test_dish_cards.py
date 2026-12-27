"""Suggestion cards: dish hits captured from catalogue tools ride the answer bubble.

Why these tests exist: the cards are an additive field on message.end, so the
contract tests must pin both directions, cards present after a catalogue search
and cards absent when nothing was searched or every hit was blocked. The unit
tests pin the capture rules (dedup, cap, field selection, guardrail filter) and
the attach rule (agent node only, each dish on at most one bubble).
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from langchain_core.messages import AIMessage

from app.agent.router import TurnStream
from app.agent.tools_binding import (
    DISH_CARD_FIELDS,
    MAX_SUGGESTED_DISHES,
    _capture_dishes,
)
from tests.test_chat_sse import names, payload_of, script, stream_turn

CARD_FIELDS = set(DISH_CARD_FIELDS)


def dish(dish_id: str, **overrides: Any) -> dict[str, Any]:
    """One judged dish hit as the tools return it, with a safe verdict by default."""
    base = {
        "dish_id": dish_id,
        "name": f"Dish {dish_id}",
        "restaurant_name": "Test Kitchen",
        "price_inr": 200,
        "veg_type": "veg",
        "spice_level": 2,
        "safe_for_me": True,
        "blocked_reasons": [],
        "allergens": [],
    }
    base.update(overrides)
    return base


def turn_with(existing: list[dict[str, Any]] | None = None) -> Any:
    return SimpleNamespace(suggested_dishes=list(existing or []))


# --- Capture rules -----------------------------------------------------------------


def test_capture_keeps_only_the_card_fields() -> None:
    turn = turn_with()
    _capture_dishes(turn, {"dishes": [dish("D1")]})
    assert len(turn.suggested_dishes) == 1
    card = turn.suggested_dishes[0]
    assert set(card.keys()) == CARD_FIELDS
    assert card["dish_id"] == "D1"
    assert card["price_inr"] == 200


def test_capture_deduplicates_and_caps_per_turn() -> None:
    turn = turn_with()
    payload = {"dishes": [dish(f"D{i}") for i in range(12)] + [dish("D0")]}
    _capture_dishes(turn, payload)
    ids = [card["dish_id"] for card in turn.suggested_dishes]
    assert len(ids) == MAX_SUGGESTED_DISHES
    assert len(set(ids)) == len(ids), "a repeated hit must not produce a second card"


def test_capture_skips_dishes_the_guardrails_blocked() -> None:
    """A card carries an Add button, so a blocked dish must never become one."""
    turn = turn_with()
    blocked = dish("D9", safe_for_me=False, blocked_reasons=["diet:nonveg"])
    _capture_dishes(turn, {"dishes": [blocked, dish("D1")]})
    assert [card["dish_id"] for card in turn.suggested_dishes] == ["D1"]


def test_capture_ignores_malformed_payloads() -> None:
    turn = turn_with()
    _capture_dishes(turn, {})
    _capture_dishes(turn, {"dishes": "not-a-list"})
    _capture_dishes(turn, {"dishes": ["junk", {"no_id": True}, dish("D1")]})
    assert [card["dish_id"] for card in turn.suggested_dishes] == ["D1"]


def test_capture_appends_to_hits_from_an_earlier_call() -> None:
    turn = turn_with([{"dish_id": "D0", "name": "Earlier"}])
    _capture_dishes(turn, {"dishes": [dish("D0"), dish("D1")]})
    assert [card["dish_id"] for card in turn.suggested_dishes] == ["D0", "D1"]


# --- Attach rules ------------------------------------------------------------------


def stream_with(dishes: list[dict[str, Any]]) -> Any:
    """A TurnStream built without its constructor, with _emit replaced by a recorder."""
    stream = TurnStream.__new__(TurnStream)
    # Capture is the only writer of suggested_dishes and it stores card fields only.
    stream.turn = turn_with([{key: d.get(key) for key in DISH_CARD_FIELDS} for d in dishes])
    stream.delta_message_id = None
    stream.message_id = None
    stream.emitted: list[tuple[str, dict[str, Any]]] = []

    def record(event: str, data: dict[str, Any]) -> None:
        stream.emitted.append((event, data))

    stream._emit = record  # type: ignore[method-assign]
    return stream


def test_the_agent_answer_carries_the_cards_then_clears_them() -> None:
    stream = stream_with([dish(f"D{i}") for i in range(8)])
    stream._handle_update("agent", {"messages": [AIMessage(content="Try the dosa.")]})
    event, payload = stream.emitted[-1]
    assert event == "message.end"
    assert len(payload["dishes"]) == 6, "at most six cards ride one bubble"
    assert set(payload["dishes"][0].keys()) == CARD_FIELDS
    assert stream.turn.suggested_dishes == [], "each dish rides at most one bubble"


def test_a_non_agent_node_never_grows_cards() -> None:
    stream = stream_with([dish("D1")])
    stream._handle_update("preview", {"messages": [AIMessage(content="Confirm?")]})
    event, payload = stream.emitted[-1]
    assert event == "message.end"
    assert "dishes" not in payload
    assert len(stream.turn.suggested_dishes) == 1, "still available to a later answer"


def test_an_answer_without_searches_carries_no_cards() -> None:
    stream = stream_with([])
    stream._handle_update("agent", {"messages": [AIMessage(content="Hello.")]})
    _, payload = stream.emitted[-1]
    assert "dishes" not in payload


# --- On the wire -------------------------------------------------------------------


async def test_a_search_answer_streams_its_dish_cards(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    user = await eval_user(diet="veg")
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
            AIMessage(content="Try the masala dosa."),
        ],
    )

    _, _, events = await stream_turn(
        client, user["headers"], {"session_id": "s-cards", "message": "find a dosa"}
    )

    ended = payload_of(events, "message.end")
    cards = ended.get("dishes")
    assert cards, f"expected dish cards after a catalogue search in {names(events)}"
    assert len(cards) <= 6
    for card in cards:
        assert set(card.keys()) == CARD_FIELDS
        assert isinstance(card["dish_id"], str) and card["dish_id"]
        assert isinstance(card["name"], str) and card["name"]
        assert isinstance(card["restaurant_name"], str) and card["restaurant_name"]
        assert isinstance(card["price_inr"], int) and card["price_inr"] > 0
        assert card["veg_type"] in ("veg", "egg", "nonveg")


async def test_a_plain_answer_streams_no_dish_cards(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    user = await eval_user(diet="veg")
    script(scripted_model, router=['{"action": "act"}'], agent=[AIMessage(content="Hello.")])

    _, _, events = await stream_turn(
        client, user["headers"], {"session_id": "s-nocards", "message": "hi"}
    )

    assert "dishes" not in payload_of(events, "message.end")


async def test_blocked_hits_never_become_cards(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """A veg customer searching chicken gets hits, but none may grow an Add button."""
    user = await eval_user(diet="veg")
    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "search_restaurants",
                        "args": {"query": "chicken"},
                        "id": "c1",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(content="I cannot offer those."),
        ],
    )

    _, _, events = await stream_turn(
        client, user["headers"], {"session_id": "s-blocked", "message": "chicken please"}
    )

    ended = payload_of(events, "message.end")
    cards = ended.get("dishes") or []
    assert all(card["veg_type"] == "veg" for card in cards)
