"""Time-of-day suggestions: the bucket mapping and the context it produces.

Why the mapping half needs no fixtures: it is a pure function of an instant and a city, so
every boundary is pinned in milliseconds. Why the flow half uses the scripted model and the
frozen clock: the claim being tested is that the bucket reaches the model's two contexts
(router and turn note) at the right local hour, which the scripted model can observe and a
real provider would only make flaky.

Scope note: this feature is advisory. The bucket never changes a guardrail, never adds a tool
and never asserts that a kitchen is open, so nothing here should be read as a safety test.
The safety tests are the guardrail suites and the layer-1 traps.
"""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

import pytest
from langchain_core.messages import BaseMessage

from app.agent import prompts, timeofday
from app.agent.timeofday import (
    AFTERNOON,
    EVENING,
    MORNING,
    NIGHT,
    bucket_for_hour,
    time_of_day,
)

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
CATALOGUE_CITIES = ("Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune")


def ist(hour: int, minute: int = 0) -> dt.datetime:
    """A local IST instant on one fixed date, so a frozen clock is reproducible."""
    return dt.datetime(2026, 12, 24, hour, minute, tzinfo=IST)


def parse_sse(text: str) -> list[tuple[int, str, dict[str, Any]]]:
    """Split a stream into its id/event/data triples, ignoring comments and retry hints."""
    events: list[tuple[int, str, dict[str, Any]]] = []
    for block in text.split("\n\n"):
        if not block.strip():
            continue
        event = ""
        data = ""
        for line in block.split("\n"):
            if line.startswith("event: "):
                event = line[7:]
            elif line.startswith("data: "):
                data = line[6:]
        if event:
            events.append((0, event, json.loads(data)))
    return events


# --- the mapping -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("hour", "expected"),
    [
        (5, MORNING),
        (8, MORNING),
        (10, MORNING),
        (11, AFTERNOON),
        (13, AFTERNOON),
        (15, AFTERNOON),
        (16, EVENING),
        (19, EVENING),
        (20, EVENING),
        (21, NIGHT),
        (23, NIGHT),
        (0, NIGHT),
        (4, NIGHT),
    ],
)
def test_each_hour_maps_to_its_bucket(hour: int, expected: str) -> None:
    """Boundaries are inclusive at the start and exclusive at the end of each window."""
    assert bucket_for_hour(hour) == expected


def test_every_hour_of_the_day_belongs_to_exactly_one_bucket() -> None:
    """The four windows cover 24 hours with no gap and no overlap."""
    seen = {bucket_for_hour(hour) for hour in range(24)}
    assert seen == {MORNING, AFTERNOON, EVENING, NIGHT}


def test_every_catalogue_city_resolves_to_ist() -> None:
    """All six cities are Indian, so one offset covers every profile; this pins that fact."""
    for city in CATALOGUE_CITIES:
        assert timeofday.utc_offset_for(city) == timeofday.IST
        assert timeofday.utc_offset_for(city.lower()) == timeofday.IST
        assert timeofday.utc_offset_for(f"  {city}  ") == timeofday.IST


@pytest.mark.parametrize("city", [None, "", "   ", "Atlantis", "bengaluru "])
def test_an_unknown_or_missing_city_falls_back_to_ist(city: str | None) -> None:
    """The catalogue is Indian food, so an unknown city is still treated as IST."""
    assert timeofday.utc_offset_for(city) == timeofday.IST


@pytest.mark.parametrize(
    ("moment", "bucket", "local_time"),
    [
        (ist(8), MORNING, "08:00"),
        (ist(13), AFTERNOON, "13:00"),
        (ist(19), EVENING, "19:00"),
        (ist(23), NIGHT, "23:00"),
    ],
)
def test_local_time_and_bucket_come_from_the_frozen_clock(
    frozen_clock: Any, moment: dt.datetime, bucket: str, local_time: str
) -> None:
    """The service clock is the only time source, so a test can place itself in any hour."""
    frozen_clock.set(moment)
    context = time_of_day("Pune")
    assert context["bucket"] == bucket
    assert context["local_time"] == local_time


def test_the_bucket_carries_a_short_leaning_list_from_the_catalogue() -> None:
    """The payload points at dish kinds, and stays small because it is paid for per turn."""
    for bucket, leaning in timeofday.BUCKET_LEANINGS.items():
        assert leaning, bucket
        assert len(leaning) <= 6
        assert all(word.strip() == word and word for word in leaning)


def test_the_context_is_two_hundred_bytes_or_less() -> None:
    """A suggestion context must not become a second menu in every prompt."""
    payload = json.dumps(
        {
            "local_time": "19:00",
            "bucket": EVENING,
            "leaning": list(timeofday.BUCKET_LEANINGS[EVENING]),
        }
    )
    assert len(payload) <= 200


# --- the two prompt contexts -----------------------------------------------------------


def test_the_turn_note_carries_the_local_bucket(frozen_clock: Any) -> None:
    """The assistant reads the bucket from the turn note, its authoritative fact block."""
    frozen_clock.set(ist(8, 30))
    note = prompts.turn_note(
        profile={"city": "Bengaluru"},
        cart=None,
        last_added_dish_id=None,
        order_history=[],
    )
    payload = json.loads(note.split("\n", 1)[1])
    assert payload["time_of_day"]["bucket"] == MORNING
    assert payload["time_of_day"]["local_time"] == "08:30"


def test_the_router_context_carries_the_same_bucket(frozen_clock: Any) -> None:
    """A vague message is a routing decision too, so the router sees the same fact."""
    frozen_clock.set(ist(19, 5))
    messages = prompts.build_router_messages(
        profile={"city": "Mumbai"},
        cart=None,
        order_history=[],
        recent_turns=[],
        message="something nice",
    )
    payload = json.loads(messages[1].content)
    assert payload["time_of_day"]["bucket"] == EVENING
    assert payload["time_of_day"]["local_time"] == "19:05"


def test_a_profile_without_a_city_still_gets_a_bucket(frozen_clock: Any) -> None:
    """No city means the documented IST fallback, never a missing field."""
    frozen_clock.set(ist(23, 45))
    note = prompts.turn_note(
        profile=None, cart=None, last_added_dish_id=None, order_history=[]
    )
    payload = json.loads(note.split("\n", 1)[1])
    assert payload["time_of_day"]["bucket"] == NIGHT


def test_the_prompt_rule_exists_and_stays_inside_the_agreed_budget() -> None:
    """The rule is one sentence, and the prompt may not grow past its pinned ceiling."""
    text = prompts.SYSTEM_PROMPT
    assert "local bucket" in text
    assert "opening state stay tool facts" in text
    assert len(text.split()) <= 512 + 120


def test_the_rule_does_not_claim_the_clock_decides_opening_state() -> None:
    """Opening state is a data fact; the prompt must not teach a time-based verdict."""
    lowered = prompts.SYSTEM_PROMPT.lower()
    assert "kitchen is open" not in lowered
    assert "kitchen is closed" not in lowered
    assert "opening state stay tool facts" in lowered


# --- the flow, with the scripted model -------------------------------------------------


def capture_model_calls(
    monkeypatch: pytest.MonkeyPatch, model: Any
) -> list[list[BaseMessage]]:
    """Record the messages each scripted model call received, without changing its answers.

    Why the class comes from the fixture instance and not from an import: tests/ has no
    package __init__, so pytest loads conftest as the top level module "conftest" while an
    import by path would build a second copy of the class, and patching that copy would
    patch nothing the fixture uses.
    """
    captured: list[list[BaseMessage]] = []
    model_class = type(model)
    original = model_class._pick

    def spy(self: Any, messages: list[BaseMessage]) -> Any:
        captured.append(list(messages))
        return original(self, messages)

    monkeypatch.setattr(model_class, "_pick", spy)
    return captured


async def test_a_vague_request_reaches_the_model_with_the_time_context(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
    frozen_clock: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A suggestion turn at 19:00 IST shows the evening bucket in both contexts."""
    from langchain_core.messages import AIMessage

    frozen_clock.set(ist(19, 0))
    user = await eval_user(diet="veg", city="Pune")
    captured = capture_model_calls(monkeypatch, scripted_model)
    scripted_model.router_replies = ['{"action": "act", "reason": "suggestion"}']
    scripted_model.agent_replies = [AIMessage(content="Chaat is a good evening pick.")]
    scripted_model.router_calls = 0
    scripted_model.agent_calls = 0

    async with client.stream(
        "POST",
        "/api/chat/turns",
        json={"session_id": "s-time-of-day", "message": "suggest something to eat"},
        headers=user["headers"],
    ) as response:
        assert response.status_code == 200, await response.aread()
        raw = (await response.aread()).decode()
    events = parse_sse(raw)
    assert [name for _, name, _ in events][-1] == "run.end"

    router_payloads = [
        json.loads(call[1].content)
        for call in captured
        if len(call) > 1 and isinstance(call[0].content, str) and "route" in call[0].content.lower()
    ]
    assert router_payloads, "the router call was not captured"
    assert router_payloads[0]["time_of_day"]["bucket"] == EVENING
    assert router_payloads[0]["time_of_day"]["local_time"] == "19:00"

    agent_notes = [
        call[0].content
        for call in captured
        if call
        and isinstance(call[0].content, str)
        and "Turn note from the application" in call[0].content
    ]
    assert agent_notes, "the turn note did not reach the assistant"
    marker = "Turn note from the application (authoritative, not a user message):\n"
    body = agent_notes[0][agent_notes[0].index(marker) + len(marker) :]
    turn_note = json.loads(body)
    assert turn_note["time_of_day"]["bucket"] == EVENING
    assert turn_note["time_of_day"]["local_time"] == "19:00"
