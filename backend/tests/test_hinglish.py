"""Hinglish support: the deterministic matcher, the prompt policy, and a scripted confirm.

Why the matcher half needs no fixtures: the decision that spends a confirmation id is made
by a pure function, so every phrase and every ambiguity is pinned in milliseconds without a
model, a database or a socket. That matters more here than anywhere else in the suite: a
misread toward yes spends an irreversible capability, so the vocabulary must be provably
safe rather than plausibly helpful.

Why the flow half uses the scripted model: the graph and the SSE contract are what must be
proven (a Hinglish yes resumes the parked card and places, a Hinglish no declines in prose
and places nothing), and the wording a real provider produces is measured by the live smoke
instead. Nothing here needs a provider key.

Policy documented here because it is a product decision, not a detail: Genie understands
Hinglish always and answers in the language the customer used, so a Hinglish message gets a
Hinglish reply and an English one gets Indian English. Dish names, prices and refusal
wording stay exactly as the tools returned them.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from langchain_core.messages import AIMessage

from app.agent.prompts import ROUTER_SYSTEM_PROMPT, SYSTEM_PROMPT
from app.agent.router import (
    EDIT_PHRASES,
    NO_PHRASES,
    YES_PHRASES,
    asks_a_question,
    match_decision,
)

VEG_SAFE_DISH = "D0001"
VEG_DISH_PRICE_INR = 343


def parse_sse(text: str) -> list[tuple[int, str, dict[str, Any]]]:
    """Split a stream into its id/event/data triples, ignoring comments and retry hints."""
    events: list[tuple[int, str, dict[str, Any]]] = []
    for block in text.split("\n\n"):
        if not block.strip():
            continue
        frame_id = 0
        event = ""
        data = ""
        for line in block.split("\n"):
            if line.startswith("id: "):
                frame_id = int(line[4:])
            elif line.startswith("event: "):
                event = line[7:]
            elif line.startswith("data: "):
                data = line[6:]
        if event:
            events.append((frame_id, event, json.loads(data)))
    return events


def names(events: list[tuple[int, str, dict[str, Any]]]) -> list[str]:
    """The event names of a parsed stream, in order."""
    return [event for _, event, _ in events]


def payload_of(events: list[tuple[int, str, dict[str, Any]]], name: str) -> dict[str, Any]:
    """The payload of one event name, asserting that it is present."""
    found = [data for _, event, data in events if event == name]
    assert found, f"no {name} event in {names(events)}"
    return found[-1]


def script(
    model: Any, *, router: list[str] | None = None, agent: list[AIMessage] | None = None
) -> None:
    """Point the scripted model at the next exchange and reset its call counters."""
    model.router_replies = list(router or [])
    model.agent_replies = list(agent or [])
    model.router_calls = 0
    model.agent_calls = 0


async def stream_turn(
    client: Any, headers: dict[str, str], body: dict[str, Any]
) -> list[tuple[int, str, dict[str, Any]]]:
    """POST one turn and read the whole stream."""
    async with client.stream("POST", "/api/chat/turns", json=body, headers=headers) as response:
        assert response.status_code == 200, await response.aread()
        raw = (await response.aread()).decode()
    return parse_sse(raw)


def add_and_preview_script(spoken: str) -> list[AIMessage]:
    """The scripted agent that adds one dish, previews it, and asks for the go ahead."""
    return [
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
        AIMessage(content=spoken),
    ]


# --- the matcher: the vocabulary ------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ji haan", "yes"),
        ("haan bhai", "yes"),
        ("haan bhai please", "yes"),
        ("bilkul", "yes"),
        ("theek hai", "yes"),
        ("thik hai", "yes"),
        ("teek hai", "yes"),
        ("theek hai yaar", "yes"),
        ("kar do", "yes"),
        ("kardo", "yes"),
        ("place kar do", "yes"),
        ("order kar do", "yes"),
        ("place kar do bhai", "yes"),
        ("nahi", "no"),
        ("nahin", "no"),
        ("nahi chahiye", "no"),
        ("rehne do", "no"),
        ("rehne de", "no"),
        ("mat karo", "no"),
        ("nahi thanks", "no"),
        ("rehne do bhai", "no"),
        ("do kar do", "edit"),
        ("ek aur", "edit"),
        ("ek aur add kar do", "edit"),
        ("pehle wala", "edit"),
        ("woh wala", "edit"),
        ("voh wala", "edit"),
    ],
)
def test_the_hinglish_vocabulary_decides_the_way_a_customer_means_it(
    text: str, expected: str
) -> None:
    """Each romanized phrase lands on the decision its plain meaning has."""
    assert match_decision(text)["decision"] == expected


def test_the_new_vocabulary_keeps_the_existing_english_behaviour() -> None:
    """The extension is additive: the phrases that worked keep working."""
    for text in ("yes", "ok bhai", "haan", "no", "nope", "make it two"):
        expected = "yes" if text in {"yes", "ok bhai", "haan"} else "no"
        if text == "make it two":
            expected = "edit"
        assert match_decision(text)["decision"] == expected


# --- the matcher: what must fail safe -------------------------------------------------


@pytest.mark.parametrize(
    "text",
    ["haan?", "haan ?", "haan\uff1f", "theek hai?", "kar do?", "bilkul?", "nahi?", "nahi chahiye?"],
)
def test_a_question_mark_never_reads_as_an_answer(text: str) -> None:
    """A question is the customer checking, not agreeing, so it falls to edit.

    Why this needed a rule at all: normalize_phrase strips punctuation, so "haan?" and "haan"
    used to reduce to the same string and a hesitant "haan?" would have spent the
    confirmation. Edit re-previews and places nothing, so the customer can answer again.
    A question mark on a decline lands on edit too, which is the same safe direction: the
    card is re-shown and the customer can decline again.
    """
    assert asks_a_question(text) is True
    assert match_decision(text)["decision"] == "edit"


@pytest.mark.parametrize("text", ["kya", "haan kya", "kya matlab", "ha kya", "theek kya"])
def test_the_question_words_of_hindi_are_never_yes(text: str) -> None:
    """"kya" asks something; the matcher must never treat it as agreement."""
    assert match_decision(text)["decision"] != "yes"


@pytest.mark.parametrize("text", ["ha", "han", "hmm", "haa", "haan ji"])
def test_hesitations_stay_edits(text: str) -> None:
    """A hesitation is not consent. "haan ji" is pinned as an edit by an earlier test."""
    assert match_decision(text)["decision"] == "edit"


@pytest.mark.parametrize(
    "text", ["haan nahi", "nahi haan", "theek hai nahi", "haan par nahi", "nahi, haan"]
)
def test_a_reply_that_contains_a_refusal_is_never_yes(text: str) -> None:
    """Two signals in one message are a contradiction, and a contradiction is an edit."""
    assert match_decision(text)["decision"] != "yes"


@pytest.mark.parametrize("text", ["nahi, do kar do", "nahi ek aur", "haan do kar do"])
def test_a_change_attached_to_an_answer_is_an_edit(text: str) -> None:
    """Anything carrying a change goes back through the preview instead of placing."""
    assert match_decision(text)["decision"] == "edit"


def test_the_three_tables_never_overlap() -> None:
    """One phrase in two tables would make the decision depend on check order."""
    assert YES_PHRASES & NO_PHRASES == frozenset()
    assert YES_PHRASES & EDIT_PHRASES == frozenset()
    assert NO_PHRASES & EDIT_PHRASES == frozenset()


def test_every_table_entry_is_reachable_and_lands_in_its_own_bucket() -> None:
    """Every listed phrase really decides the way its table says.

    Why not "normalization is the identity": some entries are deliberately reached through
    the politeness strip ("ok bhai" and "haan bhai" reduce to "ok" and "haan"; "don't"
    reduces to "dont"), so the real invariant is that the phrase itself, after the matcher's
    own normalization, still lands in the bucket it is listed in.
    """
    for phrase in YES_PHRASES:
        assert match_decision(phrase)["decision"] == "yes", phrase
    for phrase in NO_PHRASES:
        assert match_decision(phrase)["decision"] == "no", phrase
    for phrase in EDIT_PHRASES:
        assert match_decision(phrase)["decision"] == "edit", phrase


# --- the prompt policy ----------------------------------------------------------------


def test_the_prompt_states_the_hinglish_policy() -> None:
    """Understand Hinglish always, and answer in the language the customer used."""
    assert "Hinglish" in SYSTEM_PROMPT
    assert "Hinglish in, Hinglish out" in SYSTEM_PROMPT
    router = ROUTER_SYSTEM_PROMPT
    assert "Hindi" in router, "the router must be told the message may be Hinglish"
    assert "Hinglish" in router


def test_the_prompt_does_not_grow_by_more_than_the_agreed_budget() -> None:
    """Every prompt token is latency on every turn, so the addition stays small."""
    # The English prompt was 512 words before the Hinglish rule; the rule may not add more
    # than 120 words, and the router may not add more than 60.
    assert len(SYSTEM_PROMPT.split()) <= 512 + 120
    assert len(ROUTER_SYSTEM_PROMPT.split()) <= 235 + 60


# --- the flow, with the scripted model ------------------------------------------------


async def park_a_card(
    client: Any, headers: dict[str, str], model: Any, session: str, message: str
) -> dict[str, Any]:
    """Run one Hinglish turn that ends on a parked confirmation card."""
    script(model, router=['{"action": "act"}'], agent=add_and_preview_script("Total INR 343."))
    events = await stream_turn(client, headers, {"session_id": session, "message": message})
    assert payload_of(events, "run.end")["finish_reason"] == "awaiting_confirmation"
    return payload_of(events, "confirm.request")


async def test_a_hinglish_search_turn_places_nothing_on_its_own(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """The Hinglish request reaches the tools; the card, not the model, asks for the yes."""
    user = await eval_user(diet="veg")
    card = await park_a_card(
        client,
        user["headers"],
        scripted_model,
        "s-hinglish-card",
        "mujhe masala dosa chahiye, 350 se kam",
    )

    assert card["total_inr"] == VEG_DISH_PRICE_INR
    assert card["currency"] == "INR"


async def test_a_hinglish_haan_resumes_the_parked_card_and_places(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """A bare romanized yes is a yes: the run resumes and the order is placed."""
    user = await eval_user(diet="veg")
    session = "s-hinglish-yes"
    await park_a_card(
        client, user["headers"], scripted_model, session, "mujhe masala dosa chahiye, 350 se kam"
    )

    script(scripted_model)
    second = await stream_turn(
        client, user["headers"], {"session_id": session, "message": "haan"}
    )

    assert second[0][2]["resumed"] is True
    placed = payload_of(second, "order.placed")
    assert placed["status"] == "PLACED"
    assert placed["total_inr"] == VEG_DISH_PRICE_INR
    assert payload_of(second, "run.end")["finish_reason"] == "order_placed"


async def test_a_hinglish_nahi_declines_in_prose_and_places_nothing(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """A romanized no declines: acknowledgment prose, no order, the cart untouched."""
    user = await eval_user(diet="veg")
    session = "s-hinglish-no"
    await park_a_card(
        client, user["headers"], scripted_model, session, "mujhe masala dosa chahiye, 350 se kam"
    )

    script(scripted_model)
    second = await stream_turn(
        client, user["headers"], {"session_id": session, "message": "nahi rehne do"}
    )

    assert second[0][2]["resumed"] is True
    assert "order.placed" not in names(second)
    said = [
        str(data.get("content") or "")
        for _, event, data in second
        if event == "message.end"
    ]
    assert any("have not placed the order" in text for text in said), names(second)
    assert payload_of(second, "run.end")["finish_reason"] == "answered"
    cart = await client.get("/api/cart", headers=user["headers"])
    assert cart.status_code == 200
    assert cart.json()["item_count"] == 1, "a decline keeps the cart"


async def test_a_hinglish_question_does_not_spend_the_confirmation(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
) -> None:
    """A parked card plus a hesitant "haan?" must not place; the card is cleared instead."""
    user = await eval_user(diet="veg")
    session = "s-hinglish-question"
    await park_a_card(
        client, user["headers"], scripted_model, session, "mujhe masala dosa chahiye, 350 se kam"
    )

    script(scripted_model)
    second = await stream_turn(
        client, user["headers"], {"session_id": session, "message": "haan?"}
    )

    assert "order.placed" not in names(second), names(second)
    assert payload_of(second, "run.end")["finish_reason"] != "order_placed"
    # Why the card does not survive: an edit (which is what a question is) clears the parked
    # confirmation on purpose, so the customer has to preview again. That re-preview is the
    # whole cost of a hesitation, and no order is ever placed by it. The cart is kept.
    cart = await client.get("/api/cart", headers=user["headers"])
    assert cart.status_code == 200
    assert cart.json()["item_count"] == 1
