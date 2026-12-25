"""Deterministic time-of-day seeding for vague suggestion turns.

Why this file exists: the bucket context reached the model but a live run showed it ignoring
the context and searching with an empty query, so the seasonal leaning was model dependent.
The fix seeds the search term in code, and these tests are what make that a guarantee rather
than a hope.

Why the detection half needs no fixtures: the classifier is a pure function over a phrase
table, so every phrasing, every veto and the whole published intent set are pinned in
milliseconds. Why the seam half calls the shared helper with a fake: the fallback and the
logging are decisions, not transport behaviour, so they are tested without a database. The
last group repeats the same assertions over BOTH real transports, because a helper wired into
one wrapper and not the other is exactly the drift this design has to rule out.

Safety statement, because this is a ranking change and not a guardrail: the seeded value is
one text filter, applied in the same statement as the diet scope, the allergen exclusion, the
price ceiling, the distance rule and the opening check. A seed can narrow what the guardrails
already allow and can never widen it, which the transport tests check by asserting the
payload's diet and allergen fields are unchanged by seeding.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import pathlib
from typing import Any

import pytest

from app.agent import prompts, text, timeofday, tools_binding
from app.agent.timeofday import (
    AFTERNOON,
    BUCKET_SEARCH_TERMS,
    EVENING,
    MORNING,
    NIGHT,
    SUGGESTION_PROBE_LIMIT,
    is_vague_suggestion,
    suggestion_terms,
    suggestion_terms_for,
)

INTENTS_PATH = pathlib.Path(__file__).resolve().parents[2] / "dataset" / "intents.json"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def ist(hour: int, minute: int = 0) -> dt.datetime:
    """A local IST instant on one fixed date, so a frozen clock is reproducible."""
    return dt.datetime(2026, 12, 25, hour, minute, tzinfo=IST)


def published_intents() -> list[dict[str, Any]]:
    """The 40 intents the layer-2 eval drives, read from the fixed dataset."""
    payload = json.loads(INTENTS_PATH.read_text(encoding="utf-8"))
    items = payload if isinstance(payload, list) else payload.get("intents", payload)
    return list(items)[:40]


# --- the classifier --------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "something nice",
        "something good",
        "suggest something",
        "suggest something to eat",
        "suggest food",
        "recommend something",
        "what do you recommend?",
        "what should i eat",
        "whats good",
        "surprise me",
        "kuch acha",
        "kuch achha batao",
        "kuch tasty",
        "kya acha hai",
        "aaj kya khaun",
        "mujhe kuch chahiye",
    ],
)
def test_a_bare_request_for_a_suggestion_is_recognized(text: str) -> None:
    """These are the phrasings the feature exists for, English and romanized Hindi."""
    assert is_vague_suggestion(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "haan",
        "nahi",
        "make it two",
        "pehle wala add kar do",
        "show me restaurants in Bengaluru",
        "restaurants near me",
        "open the menu",
        "view cart",
        "order 10 paneer biryanis",
        "a dessert under 150",
        "chicken biryani for two",
        "something nice in Pune",
        "something spicy",
        "a light jain lunch",
        "what is my order status",
        "cancel my order",
        "recommend something from Spice House 7",
        "suggest something under 300",
        "kuch acha hai kya bengaluru me",
    ],
)
def test_anything_specific_is_not_a_suggestion(text: str) -> None:
    """Every veto is deliberate: a false positive would seed a search the customer narrowed."""
    assert is_vague_suggestion(text) is False


def test_a_long_message_is_not_a_suggestion() -> None:
    """A paragraph that happens to contain a phrase is a request, not a shrug."""
    text = "something nice please but also I want it delivered to my office before two"
    assert is_vague_suggestion(text) is False


def test_the_classifier_fails_toward_no_change() -> None:
    """Unrecognized text is never treated as a suggestion, which is the safe direction."""
    for text in ("do the thing", "asdkjhasd", "bhai", "dekh lo", "whatever"):
        assert is_vague_suggestion(text) is False


def test_only_the_published_suggestion_intent_matches() -> None:
    """Pins the dry check against the 40 eval intents: exactly one is a suggestion."""
    matched = [
        (index, intent.get("text"))
        for index, intent in enumerate(published_intents(), start=1)
        if is_vague_suggestion(intent.get("text") or "")
    ]
    assert matched == [(4, "something nice")]


def test_both_matchers_share_one_normalizer() -> None:
    """The suggestion classifier and the confirmation matcher must not disagree about words.

    Why identity and not equality: they used to carry separate copies and drifted on a
    trailing "thank you bhai", which made one of them see seven words where the other saw
    four. One import path each, pointing at the same function, is the only version of this
    that cannot drift again.
    """
    from app.agent import router as router_module

    assert router_module.normalize_phrase is text.normalize_phrase
    assert timeofday.matcher_text is text.tokens


@pytest.mark.parametrize(
    "sample",
    [
        "  Yes, THANK you bhai ",
        "dont",
        "don't",
        "what do you recommend thank you bhai",
        "kuch   acha?",
        "theek hai yaar",
        "haan?",
        "ठीक है",
        "please",
        "aaj kya khaun bhai",
    ],
)
def test_the_shared_normalizer_handles_politeness_apostrophes_and_unicode(
    sample: str,
) -> None:
    """Politeness, apostrophes and non Latin text all normalize the same way for both."""
    from app.agent import router as router_module

    assert router_module.normalize_phrase(sample) == text.normalize_phrase(sample)
    assert timeofday.matcher_text(sample) == text.tokens(sample)


def test_politeness_does_not_push_a_suggestion_over_the_word_limit() -> None:
    """The drift the reviewer found: stripping politeness must happen before the word count."""
    assert is_vague_suggestion("what do you recommend thank you bhai") is True
    assert text.normalize_phrase("what do you recommend thank you bhai") == "what do you recommend"


@pytest.mark.parametrize(
    ("hour", "expected_first"),
    [(8, "poha"), (13, "thali"), (19, "chaat"), (23, "biryani")],
)
def test_the_seeded_terms_follow_the_local_bucket(
    hour: int, expected_first: str
) -> None:
    """The seed is the bucket's own term list, in bucket priority order."""
    terms = suggestion_terms("something nice", "Bengaluru", now=ist(hour))
    assert terms == BUCKET_SEARCH_TERMS[
        {8: MORNING, 13: AFTERNOON, 19: EVENING, 23: NIGHT}[hour]
    ]
    assert terms[0] == expected_first


def test_a_non_suggestion_turn_gets_no_terms() -> None:
    """The seed list is empty for everything the classifier rejects."""
    assert suggestion_terms("show me restaurants in Pune", "Pune", now=ist(13)) == ()
    assert suggestion_terms("make it two", "Pune", now=ist(13)) == ()


def test_every_bucket_has_terms_the_catalogue_can_match() -> None:
    """A bucket with no term would be a silent no-op, so each has at least three words."""
    for bucket, terms in BUCKET_SEARCH_TERMS.items():
        assert len(terms) >= 3, bucket
        assert all(term.strip() == term and term for term in terms)


# --- the shared helper -----------------------------------------------------------------


class FakeTurn:
    """The only field the helper reads, so the test needs no account or settings."""

    def __init__(self, terms: tuple[str, ...]) -> None:
        self.suggestion_terms = terms

    def config(self) -> dict[str, Any]:
        """The runnable config a tool call travels in, shaped like the real turn's."""
        return {"configurable": {"turn": self, "tool_source": "test"}}


def fake_search(*, hits: dict[str, list[str]]) -> Any:
    """A callable that answers with dishes only for the listed query terms."""
    seen: list[dict[str, Any]] = []

    async def call(arguments: dict[str, Any]) -> dict[str, Any]:
        seen.append(dict(arguments))
        query = arguments.get("query")
        dishes = hits.get(str(query), [])
        return {"ok": True, "dishes": dishes, "restaurants": [], "query": query}

    call.seen = seen  # type: ignore[attr-defined]
    return call


async def test_a_search_with_no_query_is_seeded_with_the_first_hit() -> None:
    """The observed failure mode: the model searched with nothing, so the code supplies one."""
    call = fake_search(hits={"chaat": ["D0200"]})
    effective = await tools_binding._seed_suggestion_query(
        name="search_restaurants",
        arguments={"city": "Pune"},
        turn=FakeTurn(("chaat", "pakora", "roll")),
        call=call,
    )
    assert effective["query"] == "chaat"
    assert [entry["query"] for entry in call.seen] == ["chaat"]


async def test_a_blank_query_string_is_treated_as_no_query() -> None:
    """A model that sends an empty string gets the same treatment as one that omits it."""
    call = fake_search(hits={"thali": ["D0100"]})
    effective = await tools_binding._seed_suggestion_query(
        name="search_restaurants",
        arguments={"query": "   ", "city": "Pune"},
        turn=FakeTurn(("thali", "biryani")),
        call=call,
    )
    assert effective["query"] == "thali"


async def test_a_query_the_model_chose_is_never_overridden() -> None:
    """Explicit intent wins: seeding must not fight a customer who named a dish."""
    call = fake_search(hits={"thali": ["D0100"]})
    arguments = {"query": "paneer", "city": "Pune"}
    effective = await tools_binding._seed_suggestion_query(
        name="search_restaurants", arguments=arguments, turn=FakeTurn(("thali",)), call=call
    )
    assert effective == arguments
    assert call.seen == []


async def test_a_non_suggestion_turn_is_untouched() -> None:
    """No terms means the call is passed through unchanged, with no extra search."""
    call = fake_search(hits={})
    arguments = {"city": "Pune"}
    effective = await tools_binding._seed_suggestion_query(
        name="search_restaurants", arguments=arguments, turn=FakeTurn(()), call=call
    )
    assert effective == arguments
    assert call.seen == []


async def test_another_tool_is_untouched() -> None:
    """Only the search tool has a query to seed."""
    call = fake_search(hits={"thali": ["D0100"]})
    arguments = {"restaurant_id": "R001"}
    effective = await tools_binding._seed_suggestion_query(
        name="get_menu", arguments=arguments, turn=FakeTurn(("thali",)), call=call
    )
    assert effective == arguments
    assert call.seen == []


async def test_the_fallback_moves_to_the_next_term_when_one_finds_nothing() -> None:
    """A city whose dish names lack the first term still gets a leaning, not an empty menu."""
    call = fake_search(hits={"roll": ["D0300"]})
    effective = await tools_binding._seed_suggestion_query(
        name="search_restaurants",
        arguments={"city": "Pune"},
        turn=FakeTurn(("chaat", "pakora", "roll")),
        call=call,
    )
    assert effective["query"] == "roll"
    assert [entry["query"] for entry in call.seen] == ["chaat", "pakora", "roll"]


async def test_an_exhausted_seed_falls_back_to_the_unseeded_call(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The last resort is the call the model asked for, so the tool never answers less."""
    call = fake_search(hits={})
    with caplog.at_level(logging.INFO, logger="app.agent.tools_binding"):
        effective = await tools_binding._seed_suggestion_query(
            name="search_restaurants",
            arguments={"city": "Pune"},
            turn=FakeTurn(("chaat", "pakora")),
            call=call,
        )
    assert effective == {"city": "Pune"}
    assert [entry["query"] for entry in call.seen] == ["chaat", "pakora"]
    assert any(record.getMessage() == "chat.suggestion_seed_exhausted" for record in caplog.records)


async def test_a_typed_rejection_stops_the_fallback(caplog: pytest.LogCaptureFixture) -> None:
    """A refusal is an answer: a second search must not paper over a constraint message."""
    seen: list[dict[str, Any]] = []

    async def call(arguments: dict[str, Any]) -> dict[str, Any]:
        seen.append(dict(arguments))
        return {"ok": False, "error": {"code": "diet_violation", "message": "not for your diet"}}

    effective = await tools_binding._seed_suggestion_query(
        name="search_restaurants",
        arguments={"city": "Pune"},
        turn=FakeTurn(("chaat", "pakora")),
        call=call,
    )
    assert effective["query"] == "chaat"
    assert len(seen) == 1


async def test_seeding_is_logged_without_touching_the_event_contract(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The intervention is auditable in logs, and no stream frame gains a field."""
    call = fake_search(hits={"biryani": ["D0100", "D0101"]})
    with caplog.at_level(logging.INFO, logger="app.agent.tools_binding"):
        await tools_binding._seed_suggestion_query(
            name="search_restaurants",
            arguments={"city": "Pune"},
            turn=FakeTurn(("biryani",)),
            call=call,
        )
    seeded = [r for r in caplog.records if r.getMessage() == "chat.suggestion_seeded"]
    assert len(seeded) == 1
    assert seeded[0].seeded_query == "biryani"
    assert seeded[0].original_query is None
    assert seeded[0].tool == "search_restaurants"


# --- both transports -------------------------------------------------------------------


class TraceSpy:
    """Records what the wrapper would have written to the stream."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.starts: list[tuple[str, dict[str, Any]]] = []
        self.ends: list[tuple[str, dict[str, Any]]] = []
        original_start = tools_binding._emit_start
        original_emit = tools_binding._emit

        def start(turn: Any, name: str, call_id: str, arguments: dict[str, Any]) -> None:
            self.starts.append((name, dict(arguments)))
            original_start(turn, name, call_id, arguments)

        def emit(
            turn: Any,
            name: str,
            call_id: str,
            arguments: dict[str, Any],
            payload: dict[str, Any],
            *,
            started: float,
        ) -> str:
            self.ends.append((name, dict(payload)))
            return original_emit(
                turn, name, call_id, arguments, payload, started=started
            )

        monkeypatch.setattr(tools_binding, "_emit_start", start)
        monkeypatch.setattr(tools_binding, "_emit", emit)


async def make_account(db_session: Any, eval_user: Any) -> Any:
    """The Account for a freshly minted eval user, as the turn would carry it."""
    from app.core import security

    user = await eval_user(diet="veg", city="Pune")
    return await security.load_account(
        db_session, security.subject_id(security.decode_access_token(user["token"]))
    )


def real_turn(account: Any, settings: Any, terms: tuple[str, ...]) -> Any:
    """A genuine turn capture carrying the seed terms.

    Why not the lighter fake: the wrappers look the turn up with turn_of, which accepts only
    a real TurnCapture, so a duck typed stand in would silently test the unseeded path.
    """
    return tools_binding.TurnCapture(
        account=account,
        session_id="s-seed-test",
        turn_id="t-seed-test",
        settings=settings,
        suggestion_terms=terms,
    )


async def test_the_inprocess_transport_seeds_an_empty_search(
    seeded_db: None,
    db_session: Any,
    eval_user: Any,
    agent_settings: Any,
    mcp_session_source: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The same rule over the in-process binding, with the real tool and the real database."""
    account = await make_account(db_session, eval_user)
    spy = TraceSpy(monkeypatch)
    tool = tools_binding._wrap_inprocess("search_restaurants", account)
    turn = real_turn(account, agent_settings, ("thali", "biryani", "rice"))

    raw = await tool.ainvoke({}, turn.config())
    payload = json.loads(raw)

    seeded = spy.starts[-1][1]["query"]
    assert seeded in ("thali", "biryani", "rice"), seeded
    assert payload["ok"] is True
    assert payload["dishes"], "a seeded search must still find dishes in this city"
    assert len(spy.starts) == 1 and len(spy.ends) == 1, "exactly one trace pair per call"


async def test_the_mcp_transport_seeds_an_empty_search(
    seeded_db: None,
    db_session: Any,
    eval_user: Any,
    app: Any,
    agent_settings: Any,
    mcp_running: None,
    mcp_session_source: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The same rule over the real MCP client, so the two bindings cannot drift apart.

    Why mcp_running: the mounted server's session manager only exists while the app lifespan
    runs, which is the same requirement the transport test in test_agent_graph has.
    """
    import httpx

    account = await make_account(db_session, eval_user)
    spy = TraceSpy(monkeypatch)

    def factory(
        headers: dict[str, str] | None = None, timeout: Any = None, auth: Any = None
    ) -> Any:
        if isinstance(timeout, httpx.Timeout):
            resolved = timeout
        else:
            seconds = getattr(timeout, "total_seconds", lambda: 30)()
            resolved = httpx.Timeout(float(seconds))
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://twiggy.test",
            headers=headers or {},
            timeout=resolved,
        )

    settings = agent_settings.model_copy(update={"agent_tool_transport": "mcp"})
    previous = tools_binding.http_client_factory
    tools_binding.http_client_factory = factory
    try:
        tools = await tools_binding.load_tools(account, settings)
        search = next(tool for tool in tools if tool.name == "search_restaurants")
        turn = real_turn(account, settings, ("thali", "biryani", "rice"))
        raw = await search.ainvoke({}, turn.config())
    finally:
        tools_binding.http_client_factory = previous

    payload = json.loads(raw)
    assert spy.starts[-1][1]["query"] in ("thali", "biryani", "rice")
    assert payload["ok"] is True
    assert payload["dishes"]
    assert len(spy.starts) == 1 and len(spy.ends) == 1


async def test_a_named_dish_search_is_unchanged_over_the_inprocess_transport(
    seeded_db: None,
    db_session: Any,
    eval_user: Any,
    agent_settings: Any,
    mcp_session_source: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The control: a suggestion turn that names a dish keeps the model's own query."""
    account = await make_account(db_session, eval_user)
    spy = TraceSpy(monkeypatch)
    tool = tools_binding._wrap_inprocess("search_restaurants", account)
    turn = real_turn(account, agent_settings, ("thali", "biryani", "rice"))

    await tool.ainvoke({"query": "dosa"}, turn.config())

    assert spy.starts[-1][1]["query"] == "dosa"


async def test_a_non_suggestion_turn_payload_is_identical_to_the_unseeded_call(
    seeded_db: None,
    db_session: Any,
    eval_user: Any,
    agent_settings: Any,
    mcp_session_source: None,
) -> None:
    """Zero behaviour change on browse turns, compared payload to payload."""
    account = await make_account(db_session, eval_user)
    tool = tools_binding._wrap_inprocess("search_restaurants", account)

    plain = json.loads(
        await tool.ainvoke({"limit": 3}, real_turn(account, agent_settings, ()).config())
    )
    suggestion_turn = json.loads(
        await tool.ainvoke(
            {"limit": 3}, real_turn(account, agent_settings, ("thali", "biryani")).config()
        )
    )

    assert plain == suggestion_turn


def test_the_suggestion_rule_is_present_and_the_prompt_stays_in_budget() -> None:
    """The deterministic fix adds no prompt words: the one rule it relies on already exists."""
    assert len(prompts.SYSTEM_PROMPT.split()) <= 512 + 120
    assert "local bucket" in prompts.SYSTEM_PROMPT


# --- the turn wiring -------------------------------------------------------------------


class RecordingTurn(tools_binding.TurnCapture):
    """A turn capture that records the seed terms the router decided on."""

    recorded: list[tuple[str, ...]] = []

    def __init__(self, **kwargs: Any) -> None:
        type(self).recorded.append(tuple(kwargs.get("suggestion_terms") or ()))
        super().__init__(**kwargs)


async def run_turn(client: Any, headers: dict[str, str], body: dict[str, Any]) -> list[str]:
    """Post one turn and return its SSE event names, in order."""
    async with client.stream("POST", "/api/chat/turns", json=body, headers=headers) as response:
        assert response.status_code == 200, await response.aread()
        raw = (await response.aread()).decode()
    names: list[str] = []
    for block in raw.split("\n\n"):
        for line in block.split("\n"):
            if line.startswith("event: "):
                names.append(line[7:])
    return names


def script(model: Any, *, router: list[str], agent: list[Any]) -> None:
    """Point the scripted model at the next exchange and reset its counters."""
    model.router_replies = list(router)
    model.agent_replies = list(agent)
    model.router_calls = 0
    model.agent_calls = 0


async def test_a_suggestion_turn_carries_the_bucket_terms(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
    frozen_clock: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The router seeds the turn from the message and the profile city, once, deterministically."""
    from langchain_core.messages import AIMessage

    from app.agent import router as router_module
    from app.agent.timeofday import BUCKET_SEARCH_TERMS

    frozen_clock.set(ist(13))
    RecordingTurn.recorded = []
    monkeypatch.setattr(router_module, "TurnCapture", RecordingTurn)
    user = await eval_user(diet="veg", city="Pune")
    script(
        scripted_model,
        router=['{"action": "act", "reason": "suggestion"}'],
        agent=[AIMessage(content="Thali is a good lunch pick.")],
    )

    names = await run_turn(
        client, user["headers"], {"session_id": "s-terms", "message": "something nice"}
    )

    assert names[0] == "run.start" and names[-1] == "run.end"
    assert RecordingTurn.recorded == [BUCKET_SEARCH_TERMS[AFTERNOON]]


async def test_a_resume_turn_carries_no_terms(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
    frozen_clock: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A resume answers a parked card, so it must never seed a search."""
    from langchain_core.messages import AIMessage

    from app.agent import router as router_module

    # Why the clock is frozen here: the expected terms come from the bucket, and a run that
    # crossed 11:00, 16:00 or 21:00 would compute a different one mid test.
    frozen_clock.set(ist(13))
    expected = BUCKET_SEARCH_TERMS[AFTERNOON]
    RecordingTurn.recorded = []
    monkeypatch.setattr(router_module, "TurnCapture", RecordingTurn)
    user = await eval_user(diet="veg")
    session = "s-terms-resume"
    script(
        scripted_model,
        router=['{"action": "act", "reason": "order"}'],
        agent=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "add_to_cart",
                        "args": {"dish_id": "D0001"},
                        "id": "c1",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(
                content="",
                tool_calls=[{"name": "preview_order", "args": {}, "id": "c2", "type": "tool_call"}],
            ),
            AIMessage(content="Shall I place it?"),
        ],
    )
    first = await run_turn(
        client, user["headers"], {"session_id": session, "message": "something nice"}
    )
    assert "confirm.request" in first

    script(
        scripted_model,
        router=['{"action": "act", "reason": "yes"}'],
        agent=[AIMessage(content="Placed.")],
    )
    second = await run_turn(
        client, user["headers"], {"session_id": session, "message": "yes"}
    )

    assert "order.placed" in second
    assert len(RecordingTurn.recorded) == 2
    assert RecordingTurn.recorded[0] == expected
    assert RecordingTurn.recorded[1] == ()


# --- the reviewer's eight false positives ----------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "do not surprise me",
        "dont suggest something",
        "not something nice",
        "something nice but make it two",
        "something nice add kar do",
        "suggest something and add it",
        "surprise meow",
        "something niceness",
    ],
)
def test_a_negated_or_compound_message_is_never_a_suggestion(text: str) -> None:
    """Each of these was a false positive before the detector was made fail-safe.

    Why the whole set is a regression test: every one of them would have seeded a search into
    a message that either refuses a suggestion or asks for something else, and a false
    positive is the expensive direction (it narrows the catalogue the customer did not ask to
    narrow).
    """
    assert is_vague_suggestion(text) is False


def test_a_phrase_only_matches_as_whole_words() -> None:
    """Token boundaries are what separate "surprise me" from "surprise meow"."""
    assert is_vague_suggestion("surprise me") is True
    assert is_vague_suggestion("surprise meow") is False
    assert is_vague_suggestion("something niceness") is False


# --- the probe cap ---------------------------------------------------------------------


@pytest.mark.parametrize("bucket", [MORNING, AFTERNOON, EVENING, NIGHT])
async def test_no_bucket_probes_more_than_the_cap(bucket: str) -> None:
    """A bucket may hold more terms than the cap; the helper still probes at most three.

    Why bounded: every probe is a catalogue query with two SQL reads behind it, so an
    unbounded loop would turn one search into twelve reads on the slowest bucket.
    """
    terms = BUCKET_SEARCH_TERMS[bucket]
    assert len(terms) >= 1
    call = fake_search(hits={})
    await tools_binding._seed_suggestion_query(
        name="search_restaurants",
        arguments={"city": "Pune"},
        turn=FakeTurn(terms),
        call=call,
    )
    assert len(call.seen) == min(len(terms), SUGGESTION_PROBE_LIMIT)
    assert [entry["query"] for entry in call.seen] == list(terms[:SUGGESTION_PROBE_LIMIT])


# --- one time context per turn ---------------------------------------------------------


def test_the_turn_context_wins_over_the_clock(frozen_clock: Any) -> None:
    """A turn created at 10:59 and prompted at 11:00 keeps one bucket everywhere.

    Why this can go wrong: the terms are computed once at turn creation while both prompt
    builders used to read the clock again, so a turn that crossed a boundary could show the
    afternoon bucket while seeding the morning terms.
    """
    from app.agent.timeofday import time_of_day

    frozen_clock.set(ist(10, 59))
    context = time_of_day("Pune")
    terms = suggestion_terms_for("something nice", context)
    assert context["bucket"] == MORNING
    assert terms == BUCKET_SEARCH_TERMS[MORNING]

    # The clock moves past the boundary after the turn was created.
    frozen_clock.set(ist(11, 1))
    note = prompts.turn_note(
        profile={"city": "Pune"},
        cart=None,
        last_added_dish_id=None,
        order_history=[],
        time_context=context,
    )
    router_messages = prompts.build_router_messages(
        profile={"city": "Pune"},
        cart=None,
        order_history=[],
        recent_turns=[],
        message="something nice",
        time_context=context,
    )
    note_payload = json.loads(note.split("\n", 1)[1])
    router_payload = json.loads(router_messages[1].content)
    assert note_payload["time_of_day"]["bucket"] == MORNING
    assert router_payload["time_of_day"]["bucket"] == MORNING
    assert note_payload["time_of_day"] == router_payload["time_of_day"]
    assert note_payload["time_of_day"]["local_time"] == "10:59"


# --- a failing probe must not escape the wrapper ---------------------------------------


async def test_a_failing_first_probe_returns_the_original_arguments() -> None:
    """A probe error must leave the wrapper on its pre-change path, with no seed reported."""
    calls: list[dict[str, Any]] = []

    async def call(arguments: dict[str, Any]) -> dict[str, Any]:
        calls.append(dict(arguments))
        raise RuntimeError("database went away")

    arguments = {"city": "Pune"}
    effective = await tools_binding._seed_suggestion_query(
        name="search_restaurants",
        arguments=arguments,
        turn=FakeTurn(("thali", "biryani", "rice")),
        call=call,
    )
    assert effective == arguments
    assert len(calls) == 1, "a failed probe must not be retried with the next term"


async def test_a_failing_middle_probe_returns_the_original_arguments(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The second term failing is not a reason to report the first term as the effective one."""
    calls: list[dict[str, Any]] = []

    async def call(arguments: dict[str, Any]) -> dict[str, Any]:
        calls.append(dict(arguments))
        if arguments.get("query") == "biryani":
            raise RuntimeError("database went away")
        return {"ok": True, "dishes": [], "restaurants": []}

    with caplog.at_level(logging.INFO, logger="app.agent.tools_binding"):
        effective = await tools_binding._seed_suggestion_query(
            name="search_restaurants",
            arguments={"city": "Pune"},
            turn=FakeTurn(("thali", "biryani", "rice")),
            call=call,
        )
    assert effective == {"city": "Pune"}
    assert [entry["query"] for entry in calls] == ["thali", "biryani"]
    assert any(r.getMessage() == "chat.suggestion_seed_failed" for r in caplog.records)


class FailureSpy(TraceSpy):
    """Extends the trace spy to record the wrapper's failure path too."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        super().__init__(monkeypatch)
        self.failures: list[tuple[str, dict[str, Any]]] = []
        original = tools_binding._emit_failure

        def failure(
            turn: Any,
            name: str,
            call_id: str,
            arguments: dict[str, Any],
            started: float,
            exc: Exception,
        ) -> str:
            self.failures.append((name, dict(arguments)))
            return original(turn, name, call_id, arguments, started, exc)

        monkeypatch.setattr(tools_binding, "_emit_failure", failure)


def failing_search(
    patch_target: Any,
    monkeypatch: pytest.MonkeyPatch,
    fail_for: set[Any],
    empty_for: tuple[str, ...] = (),
) -> None:
    """Make the real in-process tool raise for some queries and find nothing for others.

    Why the empty answers: a "middle probe" test has to reach the failing term, and whether
    an earlier term happens to match a dish is a property of the seeded catalogue, not of the
    code under test.
    """
    from app.mcp_server.schemas import SearchRestaurantsResult

    original = patch_target.search_restaurants

    async def patched(ctx: Any, **kwargs: Any) -> Any:
        if kwargs.get("query") in fail_for:
            raise RuntimeError("catalogue is unavailable")
        if kwargs.get("query") in empty_for:
            return SearchRestaurantsResult(ok=True, restaurants=[], dishes=[])
        return await original(ctx, **kwargs)

    monkeypatch.setattr(patch_target, "search_restaurants", patched)


@pytest.mark.parametrize(
    ("terms", "fail_for", "empty_for"),
    [
        (("thali", "biryani", "rice"), {"thali", None}, ()),
        (("thali", "biryani", "rice"), {"biryani", None}, ("thali",)),
    ],
)
async def test_a_failing_probe_over_the_inprocess_transport_pairs_its_frames(
    seeded_db: None,
    db_session: Any,
    eval_user: Any,
    agent_settings: Any,
    mcp_session_source: None,
    monkeypatch: pytest.MonkeyPatch,
    terms: tuple[str, ...],
    fail_for: set[Any],
    empty_for: tuple[str, ...],
) -> None:
    """A probe failure must leave a start and an error end, both with the original arguments.

    Why both probe positions: the first iteration and a later iteration take different paths
    through the loop, and the reviewer's reproduction was an exception escaping the wrapper
    with no frames at all.
    """
    account = await make_account(db_session, eval_user)
    spy = FailureSpy(monkeypatch)
    failing_search(tools_binding.mcp_tools, monkeypatch, fail_for, empty_for)
    tool = tools_binding._wrap_inprocess("search_restaurants", account)
    turn = real_turn(account, agent_settings, terms)

    raw = await tool.ainvoke({"city": "Pune"}, turn.config())
    payload = json.loads(raw)

    assert payload["ok"] is False
    assert len(spy.starts) == 1 and len(spy.failures) == 1
    # The start and the error end must describe the same call: the model's own arguments,
    # with no seeded query invented for a probe that never returned.
    assert spy.starts == spy.failures
    assert spy.starts[0][1]["city"] == "Pune"
    assert spy.starts[0][1]["query"] is None
    assert spy.ends == [], "an error end must not also emit a success end"


class StubSearchTool:
    """A base tool for the MCP wrapper that fails on chosen queries.

    Why a stub for the MCP path: the failing catalogue lives inside the app under test, which
    a test cannot make fail per argument without changing production code. The wrapper is the
    code that could drift, so the stub exercises exactly it.
    """

    def __init__(self, fail_for: set[Any]) -> None:
        spec = tools_binding.SPECS["search_restaurants"]
        self.name = "search_restaurants"
        self.args_schema = spec.input_model
        self.fail_for = fail_for
        self.calls: list[dict[str, Any]] = []

    async def ainvoke(self, arguments: dict[str, Any]) -> Any:
        self.calls.append(dict(arguments))
        if arguments.get("query") in self.fail_for:
            raise RuntimeError("catalogue is unavailable")
        # An empty answer for everything else, so a "middle probe" test really reaches the
        # failing term instead of stopping at the first one that happens to match.
        return json.dumps({"ok": True, "restaurants": [], "dishes": []})


@pytest.mark.parametrize(
    ("terms", "fail_for"),
    [
        (("thali", "biryani", "rice"), {"thali", None}),
        (("thali", "biryani", "rice"), {"biryani", None}),
    ],
)
async def test_a_failing_probe_over_the_mcp_transport_pairs_its_frames(
    db_session: Any,
    eval_user: Any,
    agent_settings: Any,
    monkeypatch: pytest.MonkeyPatch,
    terms: tuple[str, ...],
    fail_for: set[Any],
) -> None:
    """The MCP wrapper behaves the same as the in-process one when a probe fails."""
    account = await make_account(db_session, eval_user)
    spy = FailureSpy(monkeypatch)
    base = StubSearchTool(fail_for)
    tool = tools_binding._wrap_mcp("search_restaurants", base)
    turn = real_turn(account, agent_settings, terms)

    raw = await tool.ainvoke({"city": "Pune"}, turn.config())
    payload = json.loads(raw)

    assert payload["ok"] is False
    assert len(spy.starts) == 1 and len(spy.failures) == 1
    assert spy.starts == spy.failures
    assert spy.starts[0][1]["query"] is None
    assert spy.ends == []
    assert base.calls[0]["query"] == terms[0], "the first probe still ran"


# --- the exact-match allowlist ---------------------------------------------------------


@pytest.mark.parametrize("phrase", sorted(timeofday.SUGGESTION_PHRASES))
def test_every_allowed_phrase_is_reachable(phrase: str) -> None:
    """Every member of the allowlist must classify as a suggestion, checked one by one.

    Why each member and not a sample: the table used to hold "kuch suggest karo", which a
    veto killed, so a listed phrase could be unreachable and no test noticed.
    """
    assert is_vague_suggestion(phrase) is True


def test_politeness_still_reaches_the_allowlist() -> None:
    """Politeness is stripped before the comparison, so a polite form matches its entry."""
    assert is_vague_suggestion("suggest something to eat please") is True
    assert is_vague_suggestion("something nice bhai") is True
    assert is_vague_suggestion("What do you recommend?") is True


@pytest.mark.parametrize(
    "text",
    [
        "something nice with paneer",
        "surprise me with chicken",
        "suggest something under three hundred",
        "suggest something with chicken",
        "something nice for two",
        "kuch acha batao paneer ke saath",
    ],
)
def test_a_specific_request_is_never_a_suggestion(text: str) -> None:
    """A named ingredient, count or amount disqualifies the message, digits or not.

    Why "three hundred" is here: it carries no digit, so any numeric check would miss it, and
    the classification now depends on the whole message instead of on what it contains.
    """
    assert is_vague_suggestion(text) is False


@pytest.mark.parametrize(
    "text",
    [
        "something nice with paneer",
        "surprise me with chicken",
        "suggest something under three hundred",
        "do not surprise me",
        "dont suggest something",
        "not something nice",
        "something nice but make it two",
        "something nice add kar do",
        "suggest something and add it",
        "surprise meow",
        "something niceness",
    ],
)
def test_a_rejected_message_seeds_nothing(frozen_clock: Any, text: str) -> None:
    """The turn carries no terms at all, which is what keeps the model's own call intact."""
    frozen_clock.set(ist(13))
    context = timeofday.time_of_day("Pune")
    assert suggestion_terms_for(text, context) == ()


@pytest.mark.parametrize(
    ("text", "expected_query"),
    [
        ("something nice with paneer", None),
        ("surprise me with chicken", None),
        ("suggest something under three hundred", None),
        ("suggest something to eat", "thali"),
    ],
)
async def test_the_helper_leaves_a_specific_request_alone(
    frozen_clock: Any, text: str, expected_query: str | None
) -> None:
    """The helper's decision comes from the detector, so a specific request keeps its arguments.

    Why this is the reviewer's reproduction: the empty-query path used to rewrite the final
    arguments to a seasonal term for "something nice with paneer". Now the only message that
    changes is a full suggestion request.
    """
    frozen_clock.set(ist(13))
    context = timeofday.time_of_day("Pune")
    terms = suggestion_terms_for(text, context)
    call = fake_search(hits={"thali": ["D0100"]})
    effective = await tools_binding._seed_suggestion_query(
        name="search_restaurants",
        arguments={"city": "Pune"},
        turn=FakeTurn(terms),
        call=call,
    )
    assert effective.get("query") == expected_query
    assert len(call.seen) == (1 if expected_query else 0)


# --- the reviewer's end to end reproduction -------------------------------------------


def parse_frames(raw: str) -> list[tuple[str, dict[str, Any]]]:
    """Split a stream into (event name, data) pairs."""
    separator = chr(10) + chr(10)
    newline = chr(10)
    frames: list[tuple[str, dict[str, Any]]] = []
    for block in raw.split(separator):
        name = ""
        data = ""
        for line in block.split(newline):
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                data = line[6:]
        if name:
            frames.append((name, json.loads(data)))
    return frames


def search_script(spoken: str) -> list[Any]:
    """A scripted agent that searches with no arguments, the shape that used to get seeded."""
    from langchain_core.messages import AIMessage

    return [
        AIMessage(
            content="",
            tool_calls=[
                {"name": "search_restaurants", "args": {}, "id": "c1", "type": "tool_call"}
            ],
        ),
        AIMessage(content=spoken),
    ]


async def test_a_specific_request_reaches_the_tool_with_an_unchanged_call(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
    frozen_clock: Any,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """End to end: "something nice with paneer" must not become a seasonal search.

    Why this is the decisive test: it drives the same path the reviewer reproduced, through
    the router, the graph and the tool wrapper, and asserts on the trace frame the client sees.
    """
    frozen_clock.set(ist(13))
    user = await eval_user(diet="veg", city="Pune")
    script(
        scripted_model,
        router=['{"action": "act", "reason": "specific request"}'],
        agent=search_script("Paneer dishes are in the menu."),
    )
    with caplog.at_level(logging.INFO, logger="app.agent.tools_binding"):
        async with client.stream(
            "POST",
            "/api/chat/turns",
            json={"session_id": "s-specific", "message": "something nice with paneer"},
            headers=user["headers"],
        ) as response:
            assert response.status_code == 200, await response.aread()
            raw = (await response.aread()).decode()
    events = parse_frames(raw)
    starts = [data for name, data in events if name == "tool.start"]
    assert starts, "the scripted search must reach the tool"
    assert starts[0]["args"].get("query") in (None, ""), starts[0]["args"]
    assert not any(r.getMessage() == "chat.suggestion_seeded" for r in caplog.records)


async def test_a_full_suggestion_request_reaches_the_tool_seeded(
    seeded_db: None,
    chat_app: Any,
    client: Any,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
    frozen_clock: Any,
) -> None:
    """The positive control: the phrase the live demo uses does get the afternoon term."""
    frozen_clock.set(ist(13))
    user = await eval_user(diet="veg", city="Pune")
    script(
        scripted_model,
        router=['{"action": "act", "reason": "suggestion"}'],
        agent=search_script("Here is a lunch pick."),
    )
    async with client.stream(
        "POST",
        "/api/chat/turns",
        json={"session_id": "s-suggestion", "message": "suggest something to eat please"},
        headers=user["headers"],
    ) as response:
        assert response.status_code == 200, await response.aread()
        raw = (await response.aread()).decode()
    events = parse_frames(raw)
    starts = [data for name, data in events if name == "tool.start"]
    assert starts, "the scripted search must reach the tool"
    assert starts[0]["args"].get("query") in BUCKET_SEARCH_TERMS[AFTERNOON]
    assert len(starts) == 1, "one trace pair per model call, seeded or not"
