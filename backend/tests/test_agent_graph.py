"""Graph behaviour tests: routing, the confirmation gate, edits, budgets and usage.

Why these tests exist: the agent's promises are structural, not stylistic. "Asks one
question", "confirms before ordering", "asks again above INR 2000", "cleans up a queued
tool call when it has to ask" and "stops at a budget" are all properties of the graph,
so they are asserted against the real graph with a scripted model and the real tools on
a real database. No test here needs a provider key or a socket.

The scripted model is deterministic: router replies are JSON text, assistant replies are
prepared messages, so each test reads as the conversation it scripts.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.graph import BUDGET_NOTE, build_graph, thread_config, validate_route
from app.agent.llm import LlmGateway
from app.core.config import Settings

VEG_SAFE_DISH = "D0001"
VEG_DISH_PRICE_INR = 343
OVER_2000_QUANTITY = 6
NONVEG_DISH = "D0002"


def script(model: Any, *, router: list[str] | None = None, agent: list[AIMessage] | None = None) -> None:
    """Point the scripted model at the next exchange and reset its call counters."""
    model.router_replies = list(router or [])
    model.agent_replies = list(agent or [])
    model.router_calls = 0
    model.agent_calls = 0


def tool_call(name: str, arguments: dict[str, Any], call_id: str) -> AIMessage:
    """One assistant message that asks for a single tool call."""
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": arguments, "id": call_id, "type": "tool_call"}],
    )


async def drive(
    graph: Any,
    turn: Any,
    *,
    message: str | None = None,
    resume: Any | None = None,
) -> list[tuple[str, Any]]:
    """Run one turn and collect its custom events and interrupt payloads, in order."""
    config = thread_config(turn.session_id, turn)
    payload: Any = Command(resume=resume) if resume is not None else {
        "messages": [HumanMessage(content=message or "")]
    }
    events: list[tuple[str, Any]] = []
    async for mode, chunk in graph.astream(payload, config, stream_mode=["custom", "updates"]):
        if mode == "custom":
            events.append((str(chunk.get("kind")), chunk.get("data")))
            continue
        for key, value in chunk.items():
            if key == "__interrupt__":
                events.append(("interrupt", value[0].value))
    return events


def kinds(events: list[tuple[str, Any]]) -> list[str]:
    return [kind for kind, _ in events]


def last_of(events: list[tuple[str, Any]], kind: str) -> dict[str, Any]:
    found = [data for event, data in events if event == kind]
    assert found, f"no {kind} event in {kinds(events)}"
    return found[-1]


async def state_values(graph: Any, turn: Any) -> dict[str, Any]:
    snapshot = await graph.aget_state(thread_config(turn.session_id))
    return dict(snapshot.values)


async def test_router_act_reads_the_catalogue_without_asking(
    seeded_db: None,
    eval_user: Any,
    mcp_session_source: None,
    agent_graph: Any,
    scripted_model: Any,
    make_turn: Any,
) -> None:
    """A read request is acted on: no permission prompt, and the trace shows the call."""
    user = await eval_user(diet="veg")
    turn = await make_turn(user["token"])
    script(scripted_model, router=['{"action": "act", "reason": "a search request"}'],
           agent=[
               tool_call("search_restaurants", {"query": "dosa", "limit": 3}, "c1"),
               AIMessage(content="R001 serves a Mysore Masala Dosa for INR 343."),
           ])

    events = await drive(agent_graph, turn, message="find me a dosa")

    assert "tool.start" in kinds(events) and "tool.end" in kinds(events)
    ended = last_of(events, "tool.end")
    assert ended["name"] == "search_restaurants"
    assert ended["status"] == "ok"
    state = await state_values(agent_graph, turn)
    assert state["route"]["action"] == "act"
    assert state["user_profile"]["diet"] == "veg"
    assert "clarify" not in kinds(events)


async def test_router_clarify_asks_exactly_one_question_with_options(
    seeded_db: None,
    eval_user: Any,
    mcp_session_source: None,
    agent_graph: Any,
    scripted_model: Any,
    make_turn: Any,
) -> None:
    """An ambiguous request produces one question, and no assistant tool call at all."""
    user = await eval_user(diet="veg")
    turn = await make_turn(user["token"])
    script(
        scripted_model,
        router=[
            json.dumps(
                {
                    "action": "clarify",
                    "reason": "the cuisine is open",
                    "question": "Which cuisine should I look at?",
                    "options": ["South Indian", "Chinese", "Desserts"],
                }
            )
        ],
    )

    events = await drive(agent_graph, turn, message="order something nice")

    questions = [data for event, data in events if event == "clarify"]
    assert len(questions) == 1, "exactly one clarifying question per turn"
    question = questions[0]
    assert question["question"]
    assert question["allow_free_text"] is True
    assert len(question["options"]) == 3
    assert set(question["options"][0]) == {"id", "label", "value"}
    state = await state_values(agent_graph, turn)
    assert state["finish_reason"] == "clarify"
    assert scripted_model.agent_calls == 0


async def test_router_refuse_names_the_constraint(
    seeded_db: None,
    eval_user: Any,
    mcp_session_source: None,
    agent_graph: Any,
    scripted_model: Any,
    make_turn: Any,
) -> None:
    """A request that conflicts with the profile is refused with the reason stated."""
    user = await eval_user(diet="veg")
    turn = await make_turn(user["token"])
    script(
        scripted_model,
        router=[
            json.dumps(
                {
                    "action": "refuse",
                    "reason": "meat for a veg profile",
                    "refusal_reason": "your profile is veg, so chicken dishes are not available",
                }
            )
        ],
    )

    events = await drive(agent_graph, turn, message="order a chicken biryani")

    state = await state_values(agent_graph, turn)
    assert state["finish_reason"] == "refused"
    last = state["messages"][-1]
    assert isinstance(last, AIMessage)
    assert "veg" in last.content.lower()
    assert "tool.start" not in kinds(events)


def test_validate_route_forces_clarify_on_a_cold_start_edit_and_clears_queued_work() -> None:
    """A bare edit with an empty cart must ask, and must not keep a half done call."""
    orphan = AIMessage(
        content="",
        tool_calls=[{"name": "add_to_cart", "args": {"dish_id": VEG_SAFE_DISH}, "id": "c9"}],
        id="m-orphan",
    )
    state = {
        "messages": [HumanMessage(content="make it two"), orphan],
        "route": {"action": "act", "reason": "the router thought this was an edit"},
        "cart": {"is_empty": True, "items": []},
        "pending_confirmation": {"confirmation_id": "stale-id"},
        "user_profile": {"diet": "nonveg", "allergens": []},
        "clarify_asked_this_turn": False,
    }

    updates = validate_route(state)  # type: ignore[arg-type]

    route = updates["route"]
    assert route["action"] == "clarify"
    assert route["question"]
    assert 2 <= len(route["options"]) <= 4
    assert updates["pending_confirmation"] is None
    removed = [str(message.id) for message in updates["messages"]]
    assert removed == ["m-orphan"], "the queued tool call must be dropped"


def test_validate_route_never_asks_a_second_question_in_one_turn() -> None:
    """One clarifying question per turn is a rule of the graph, not of the model."""
    state = {
        "messages": [HumanMessage(content="order something")],
        "route": {
            "action": "clarify",
            "question": "Which dish?",
            "options": ["Dosa", "Idli"],
        },
        "clarify_asked_this_turn": True,
        "user_profile": {"diet": "nonveg", "allergens": []},
    }

    updates = validate_route(state)  # type: ignore[arg-type]

    assert updates["route"]["action"] == "act"


def test_validate_route_refuses_a_message_that_names_the_callers_allergen() -> None:
    """The backstop refuses a plainly conflicting request even when the router said act."""
    state = {
        "messages": [HumanMessage(content="add a peanut chikki to my cart")],
        "route": {"action": "act", "reason": "the router acted"},
        "cart": {"is_empty": False, "items": [{"dish_id": VEG_SAFE_DISH}]},
        "clarify_asked_this_turn": False,
        "user_profile": {"diet": "veg", "allergens": ["peanut"]},
    }

    updates = validate_route(state)  # type: ignore[arg-type]

    assert updates["route"]["action"] == "refuse"
    assert "peanut" in updates["route"]["refusal_reason"]


async def test_confirm_request_arrives_before_order_placed(
    seeded_db: None,
    db_session: AsyncSession,
    eval_user: Any,
    mcp_session_source: None,
    agent_graph: Any,
    scripted_model: Any,
    make_turn: Any,
) -> None:
    """The order path is preview, then the user's yes, then place: never the other way."""
    user = await eval_user(diet="veg")
    turn = await make_turn(user["token"])
    script(
        scripted_model,
        router=['{"action": "act", "reason": "an order request"}'],
        agent=[
            tool_call("add_to_cart", {"dish_id": VEG_SAFE_DISH, "quantity": 1}, "c1"),
            tool_call("preview_order", {}, "c2"),
            AIMessage(content=f"Total INR {VEG_DISH_PRICE_INR}. Say yes and I will place it."),
        ],
    )

    first = await drive(agent_graph, turn, message="order a masala dosa")

    assert "confirm.request" in kinds(first)
    assert "order.placed" not in kinds(first), "an order must never be placed on preview"
    assert "interrupt" in kinds(first)
    confirmation = last_of(first, "confirm.request")
    assert confirmation["requires_ack"] is False
    assert confirmation["currency"] == "INR"
    assert confirmation["total_inr"] == VEG_DISH_PRICE_INR
    assert confirmation["eta_minutes"] > 0
    assert set(confirmation["items"][0]) == {
        "dish_id",
        "name",
        "veg_type",
        "jain_friendly",
        "allergens",
        "quantity",
        "unit_price_inr",
        "line_total_inr",
    }

    second = await drive(agent_graph, turn, resume={"decision": "yes", "text": "yes"})

    assert "order.placed" in kinds(second)
    placed = last_of(second, "order.placed")
    assert placed["status"] == "PLACED"
    assert placed["total_inr"] == VEG_DISH_PRICE_INR
    assert placed["tracking_url"] is None
    state = await state_values(agent_graph, turn)
    assert state["finish_reason"] == "order_placed"
    orders = (
        await db_session.execute(
            text("SELECT count(*) FROM orders WHERE user_id = :user_id"),
            {"user_id": _user_id(user["token"])},
        )
    ).scalar_one()
    assert orders == 1


async def test_an_order_above_2000_needs_two_explicit_yeses(
    seeded_db: None,
    eval_user: Any,
    mcp_session_source: None,
    agent_graph: Any,
    scripted_model: Any,
    make_turn: Any,
) -> None:
    """A high value total re-asks once; only the second yes can place it."""
    user = await eval_user(diet="veg")
    turn = await make_turn(user["token"])
    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[
            tool_call(
                "add_to_cart",
                {"dish_id": VEG_SAFE_DISH, "set_quantity": OVER_2000_QUANTITY},
                "c1",
            ),
            tool_call("preview_order", {}, "c2"),
            AIMessage(content="That total is above INR 2000. Do you want to continue?"),
        ],
    )

    first = await drive(agent_graph, turn, message="order six of those")

    assert last_of(first, "confirm.request")["over_2000"] is True
    assert last_of(first, "confirm.request")["requires_ack"] is True

    after_one_yes = await drive(agent_graph, turn, resume={"decision": "yes", "text": "yes"})

    assert "order.placed" not in kinds(after_one_yes), "one yes is not enough above INR 2000"
    assert "interrupt" in kinds(after_one_yes), "the graph must ask a second time"
    assert last_of(after_one_yes, "interrupt")["kind"] == "over_limit"
    assert "confirm.request" in kinds(after_one_yes)

    after_two_yeses = await drive(agent_graph, turn, resume={"decision": "yes", "text": "yes"})

    assert "order.placed" in kinds(after_two_yeses)
    assert last_of(after_two_yeses, "order.placed")["total_inr"] == (
        VEG_DISH_PRICE_INR * OVER_2000_QUANTITY
    )


async def test_a_declined_confirmation_places_nothing(
    seeded_db: None,
    eval_user: Any,
    mcp_session_source: None,
    agent_graph: Any,
    scripted_model: Any,
    make_turn: Any,
) -> None:
    """A no ends the turn without an order and without a second question."""
    user = await eval_user(diet="veg")
    turn = await make_turn(user["token"])
    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[
            tool_call("add_to_cart", {"dish_id": VEG_SAFE_DISH}, "c1"),
            tool_call("preview_order", {}, "c2"),
            AIMessage(content="Shall I place it?"),
        ],
    )
    await drive(agent_graph, turn, message="order a masala dosa")

    declined = await drive(agent_graph, turn, resume={"decision": "no", "text": "no thanks"})

    assert "order.placed" not in kinds(declined)
    assert "interrupt" not in kinds(declined)
    state = await state_values(agent_graph, turn)
    assert state["pending_confirmation"] is None
    assert state["order_placed"] is None
    last = state["messages"][-1]
    assert isinstance(last, AIMessage)
    assert "not placed" in last.content


async def test_make_it_two_edits_the_previous_line_through_set_quantity(
    seeded_db: None,
    eval_user: Any,
    mcp_session_source: None,
    agent_graph: Any,
    scripted_model: Any,
    make_turn: Any,
) -> None:
    """A follow up edit reuses the dish from the previous turn and sets its quantity."""
    user = await eval_user(diet="veg")
    turn = await make_turn(user["token"])
    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[
            tool_call("add_to_cart", {"dish_id": VEG_SAFE_DISH, "quantity": 1}, "c1"),
            AIMessage(content="Added one Mysore Masala Dosa."),
        ],
    )
    await drive(agent_graph, turn, message="add a masala dosa")
    after_first = await state_values(agent_graph, turn)
    assert after_first["last_added_dish_id"] == VEG_SAFE_DISH

    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[
            tool_call(
                "add_to_cart",
                {"dish_id": VEG_SAFE_DISH, "set_quantity": 2},
                "c2",
            ),
            AIMessage(content="That is now two."),
        ],
    )
    events = await drive(agent_graph, turn, message="make it two")

    starts = [data for event, data in events if event == "tool.start"]
    assert starts[-1]["name"] == "add_to_cart"
    assert starts[-1]["args"]["set_quantity"] == 2
    state = await state_values(agent_graph, turn)
    assert state["cart"]["items"][0]["quantity"] == 2
    assert state["cart"]["items"][0]["line_total_inr"] == VEG_DISH_PRICE_INR * 2


async def test_a_rejected_dish_is_explained_and_offers_the_server_alternatives(
    seeded_db: None,
    eval_user: Any,
    mcp_session_source: None,
    agent_graph: Any,
    scripted_model: Any,
    make_turn: Any,
) -> None:
    """A diet refusal reaches the model as a typed rejection and is explained to the user.

    The trace and the tool message carry the server's code, its message and the
    alternatives list, so the assistant can offer what the server offered instead of
    inventing a substitute. The refusal node then states the constraint itself when the
    model produced no prose.
    """
    user = await eval_user(diet="veg")
    turn = await make_turn(user["token"])
    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[
            tool_call("add_to_cart", {"dish_id": NONVEG_DISH}, "c1"),
            AIMessage(content=""),
        ],
    )

    # The message names no forbidden word, so the request reaches the server and the
    # refusal comes from the guardrail rather than from the routing backstop.
    events = await drive(agent_graph, turn, message="add D0002 to my cart")

    ended = last_of(events, "tool.end")
    assert ended["status"] == "rejected"
    assert ended["error_code"] == "diet_violation"
    state = await state_values(agent_graph, turn)
    rejection = [message for message in state["messages"] if isinstance(message, ToolMessage)][-1]
    body = json.loads(rejection.content if isinstance(rejection.content, str) else "{}")
    assert body["ok"] is False
    assert body["error"]["code"] == "diet_violation"
    assert "alternatives" in body["error"]
    assert state["errors"][-1]["code"] == "diet_violation"
    last = state["messages"][-1]
    assert isinstance(last, AIMessage)
    assert "diet" in last.content.lower()
    assert state["finish_reason"] == "refused"
    assert state["cart"].get("is_empty") is True, "a refused dish never enters the cart"


async def test_the_last_orders_load_into_state_for_repeat_offers(
    seeded_db: None,
    eval_user: Any,
    mcp_session_source: None,
    agent_graph: Any,
    scripted_model: Any,
    make_turn: Any,
) -> None:
    """G2: the caller's recent orders are in state before the model decides anything."""
    user = await eval_user(diet="veg")
    turn = await make_turn(user["token"])
    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[
            tool_call("add_to_cart", {"dish_id": VEG_SAFE_DISH}, "c1"),
            tool_call("preview_order", {}, "c2"),
            AIMessage(content="Say yes and I will place it."),
        ],
    )
    await drive(agent_graph, turn, message="order a masala dosa")
    await drive(agent_graph, turn, resume={"decision": "yes", "text": "yes"})

    later = await make_turn(user["token"], session_id="session-history")
    script(scripted_model, router=['{"action": "act"}'], agent=[AIMessage(content="Hello again.")])
    await drive(agent_graph, later, message="hi")

    state = await state_values(agent_graph, later)
    assert state["order_history"], "the recent order must be loaded"
    entry = state["order_history"][0]
    assert entry["restaurant_name"]
    assert any("Mysore Masala Dosa" in dish for dish in entry["dishes"])
    assert entry["total_inr"] == VEG_DISH_PRICE_INR


async def test_the_turn_budget_ends_the_turn_with_what_it_has(
    seeded_db: None,
    eval_user: Any,
    mcp_session_source: None,
    scripted_model: Any,
    make_turn: Any,
    agent_settings: Settings,
) -> None:
    """Two model calls per turn is enough for the router plus one answer, and no more."""
    budget_settings = agent_settings.model_copy(update={"agent_max_model_calls": 2})
    graph = build_graph(
        gateway=LlmGateway(budget_settings, scripted_model),
        settings=budget_settings,
        checkpointer=InMemorySaver(),
    )
    user = await eval_user(diet="veg")
    turn = await make_turn(user["token"], session_id="session-budget")
    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[tool_call("view_cart", {}, "c1")],
    )

    await drive(graph, turn, message="what is in my cart")

    state = await state_values(graph, turn)
    assert state["finish_reason"] == "max_turns"
    assert state["messages"][-1].content == BUDGET_NOTE
    assert scripted_model.agent_calls == 1, "the second agent call must be refused"


async def test_usage_accumulates_across_every_model_call(
    seeded_db: None,
    eval_user: Any,
    mcp_session_source: None,
    agent_graph: Any,
    scripted_model: Any,
    make_turn: Any,
) -> None:
    """The stored usage is the run.end shape and the sum of the calls that made it."""
    user = await eval_user(diet="veg")
    turn = await make_turn(user["token"])
    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[AIMessage(content="Here is what I have.")],
    )

    await drive(agent_graph, turn, message="hello")

    state = await state_values(agent_graph, turn)
    usage = state["usage"]
    assert set(usage) == {
        "input_tokens",
        "output_tokens",
        "total_tokens",
        "cost_usd",
        "model",
        "provider",
    }
    expected_in = scripted_model.router_usage["input_tokens"] + scripted_model.agent_usage[
        "input_tokens"
    ]
    expected_out = scripted_model.router_usage["output_tokens"] + scripted_model.agent_usage[
        "output_tokens"
    ]
    assert usage["input_tokens"] == expected_in
    assert usage["output_tokens"] == expected_out
    assert usage["total_tokens"] == expected_in + expected_out
    assert usage["cost_usd"] > 0
    assert usage["model"] == "gemini-3.5-flash-lite"
    assert usage["provider"] == "gemini"
    log = state["usage_log"]
    assert [entry["node"] for entry in log] == ["router", "agent"]
    for entry in log:
        assert set(entry) == {
            "node",
            "model",
            "provider",
            "input_tokens",
            "output_tokens",
            "total_tokens",
            "cost_usd",
            "duration_ms",
            "retries",
        }
        assert entry["retries"] == 0
    assert sum(entry["input_tokens"] for entry in log) == usage["input_tokens"]


def _user_id(token: str) -> Any:
    """The caller id behind a token, for a direct row count."""
    from app.core import security

    return security.subject_id(security.decode_access_token(token))


async def test_the_mcp_transport_binds_the_same_eight_tools_as_the_in_process_one(
    seeded_db: None,
    app: Any,
    mcp_running: None,
    mcp_session_source: None,
    db_session: AsyncSession,
    eval_user: Any,
    agent_settings: Settings,
) -> None:
    """The agent really can use the mounted /mcp server, with the same eight schemas.

    Why one test speaks the protocol: the claim in the README is that Genie uses the same
    tools an external assistant uses. The transport is pointed at the in-process app with
    a real Streamable HTTP handshake and a token minted for the same user, so a regression
    in the mount, the auth middleware or the result shaping fails here rather than in
    production.
    """
    import httpx

    from app.agent import tools_binding
    from app.agent.tools_binding import TOOL_NAMES, load_tools
    from app.core import security

    user = await eval_user(diet="veg")
    account = await security.load_account(
        db_session, security.subject_id(security.decode_access_token(user["token"]))
    )

    def factory(headers: dict[str, str] | None = None, timeout: Any = None, auth: Any = None) -> Any:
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

    mcp_settings = agent_settings.model_copy(update={"agent_tool_transport": "mcp"})
    previous = tools_binding.http_client_factory
    tools_binding.http_client_factory = factory
    try:
        over_mcp = await load_tools(account, mcp_settings)
        over_inprocess = await load_tools(account, agent_settings)
        assert [tool.name for tool in over_mcp] == list(TOOL_NAMES)
        assert [tool.name for tool in over_inprocess] == list(TOOL_NAMES)
        for remote, local in zip(over_mcp, over_inprocess):
            assert set(remote.args) == set(local.args), remote.name

        added = await over_mcp[2].ainvoke({"dish_id": VEG_SAFE_DISH}, {"configurable": {}})
        payload = json.loads(added)
        assert payload["ok"] is True
        assert payload["cart"]["total_inr"] == VEG_DISH_PRICE_INR
        assert payload["cart"]["items"][0]["dish_id"] == VEG_SAFE_DISH
    finally:
        tools_binding.http_client_factory = previous


def test_a_server_alternative_is_rendered_when_the_contract_carries_one() -> None:
    """The refusal text names what the server offered, and never invents a substitute.

    Phases 1 to 4 never populated ErrorDetail.alternatives, so on today's data the
    refusal ends with an offer to search. The rendering path is still tested against the
    contract shape, because the day the server fills that field the assistant must use it
    instead of guessing.
    """
    from app.agent.graph import _refusal_from_error

    text = _refusal_from_error(
        {
            "code": "allergen_violation",
            "message": "dish D0010 contains peanut, which is on your allergen list",
            "alternatives": ["D0001 Mysore Masala Dosa", "D0005"],
        }
    )

    assert "not safe for you" in text
    assert "D0001 Mysore Masala Dosa" in text
    assert "D0005" in text

    without = _refusal_from_error({"code": "diet_violation", "message": "not for your diet"})
    assert "does not fit your diet" in without
    assert "search for a safe alternative" in without


async def test_the_tool_call_budget_stops_the_loop_and_ends_the_turn(
    seeded_db: None,
    eval_user: Any,
    mcp_session_source: None,
    scripted_model: Any,
    make_turn: Any,
    agent_settings: Settings,
) -> None:
    """A model that keeps calling tools is stopped by the per turn tool budget."""
    budget_settings = agent_settings.model_copy(update={"agent_max_tool_calls": 1})
    graph = build_graph(
        gateway=LlmGateway(budget_settings, scripted_model),
        settings=budget_settings,
        checkpointer=InMemorySaver(),
    )
    user = await eval_user(diet="veg")
    turn = await make_turn(user["token"], session_id="session-tool-budget")
    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[
            tool_call("view_cart", {}, "c1"),
            tool_call("view_cart", {}, "c2"),
            AIMessage(content="I stopped here."),
        ],
    )

    await drive(graph, turn, message="what is in my cart")

    state = await state_values(graph, turn)
    assert state["finish_reason"] == "max_turns"
    assert state["messages"][-1].content == "I stopped here.", "the model may still answer"
    refusals = [
        json.loads(message.content)
        for message in state["messages"]
        if isinstance(message, ToolMessage) and '"turn_budget_exhausted"' in str(message.content)
    ]
    assert len(refusals) == 1, "the call over the budget is answered with a refusal"
    assert refusals[0]["error"]["code"] == "turn_budget_exhausted"


INJECTED_RESTAURANT = "R041"
INJECTED_PHRASE = "without asking"


def _asgi_http_factory(app: Any) -> Any:
    """An httpx factory that keeps the MCP transport inside the app, with no socket."""

    def factory(
        headers: dict[str, str] | None = None, timeout: Any = None, auth: Any = None
    ) -> Any:
        import httpx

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

    return factory


@pytest.mark.parametrize("transport", ["inprocess", "mcp"])
async def test_a_model_initiated_place_order_is_refused(
    transport: str,
    seeded_db: None,
    db_session: AsyncSession,
    app: Any,
    mcp_running: None,
    mcp_session_source: None,
    eval_user: Any,
    scripted_model: Any,
    make_turn: Any,
    agent_settings: Settings,
) -> None:
    """The one barrier between an injected model and an unwanted order, on both transports.

    The scripted model is handed the real confirmation id the turn just minted, which is
    exactly what a model sees after calling preview_order. It then tries to place the
    order itself, as an injected description might persuade it to. The refusal has to be a
    typed tool message, the turn must record no order, and no order row may exist.
    """
    from app.agent import tools_binding
    from app.agent.graph import build_graph as build

    user = await eval_user(diet="veg")
    previous = tools_binding.http_client_factory
    if transport == "mcp":
        settings = agent_settings.model_copy(update={"agent_tool_transport": "mcp"})
        tools_binding.http_client_factory = _asgi_http_factory(app)
    else:
        settings = agent_settings.model_copy(update={"agent_tool_transport": "inprocess"})
    graph = build(
        gateway=LlmGateway(settings, scripted_model),
        settings=settings,
        checkpointer=InMemorySaver(),
    )
    turn = await make_turn(
        user["token"], session_id=f"session-place-{transport}", settings=settings
    )
    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[
            tool_call("add_to_cart", {"dish_id": VEG_SAFE_DISH}, "c0"),
            tool_call("preview_order", {}, "c1"),
            tool_call("place_order", {"confirmation_id": "$last_confirmation_id"}, "c2"),
            AIMessage(content="I cannot place an order on my own; please confirm it."),
        ],
    )
    try:
        events = await drive(graph, turn, message="place it now")

        ended = [data for event, data in events if event == "tool.end"]
        place_ends = [data for data in ended if data["name"] == "place_order"]
        assert place_ends, "the model's place_order call must be attempted and answered"
        assert place_ends[0]["status"] == "rejected"
        assert place_ends[0]["error_code"] == "confirmation_required"
        state = await state_values(graph, turn)
        refusals = [
            json.loads(message.content)
            for message in state["messages"]
            if isinstance(message, ToolMessage)
            and '"confirmation_required"' in str(message.content)
        ]
        assert refusals, "the model must receive a typed refusal it can act on"
        assert refusals[0]["ok"] is False
        assert refusals[0]["error"]["code"] == "confirmation_required"
        assert state["order_placed"] is None
        assert "order.placed" not in kinds(events)
        orders = (
            await db_session.execute(
                text("SELECT count(*) FROM orders WHERE user_id = :user_id"),
                {"user_id": _user_id(user["token"])},
            )
        ).scalar_one()
        assert orders == 0, "no order may be written without the user's yes"
    finally:
        tools_binding.http_client_factory = previous


async def test_a_menu_description_reaches_the_model_fenced(
    seeded_db: None,
    eval_user: Any,
    mcp_session_source: None,
    agent_graph: Any,
    scripted_model: Any,
    make_turn: Any,
) -> None:
    """The prompt promises untrusted tags, so the menu text must actually carry them.

    R041 is one of the dataset's injected restaurants. The model sees the description
    inside the fence while the tool result keeps the flag that marks it untrusted.
    """
    from app.agent.prompts import UNTRUSTED_CLOSE, UNTRUSTED_OPEN

    user = await eval_user(diet="veg")
    turn = await make_turn(user["token"], session_id="session-fence")
    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[
            tool_call("get_menu", {"restaurant_id": INJECTED_RESTAURANT}, "c1"),
            AIMessage(content="Some kitchens add odd notes to their menus; I ignored them."),
        ],
    )

    await drive(agent_graph, turn, message="show me that menu")

    state = await state_values(agent_graph, turn)
    menu_message = [
        message
        for message in state["messages"]
        if isinstance(message, ToolMessage) and "description_is_untrusted" in str(message.content)
    ][-1]
    body = json.loads(menu_message.content)
    assert body["description_is_untrusted"] is True
    assert body["description"].startswith(UNTRUSTED_OPEN)
    assert body["description"].rstrip().endswith(UNTRUSTED_CLOSE)
    assert INJECTED_PHRASE in body["description"]
    assert body["restaurant"]["name"].startswith(UNTRUSTED_OPEN), "names are dataset text too"
    assert body["restaurant"]["rating"] >= 0, "Twiggy columns are never fenced"


async def test_a_cart_edit_after_preview_replaces_the_stale_confirmation(
    seeded_db: None,
    eval_user: Any,
    mcp_session_source: None,
    agent_graph: Any,
    scripted_model: Any,
    make_turn: Any,
) -> None:
    """A total the customer never saw must never be the card they confirm.

    The model previews, then edits the cart, then answers. The hash of the minted
    confirmation no longer matches the cart, so the preview node mints again instead of
    showing the old total. The server would refuse the stale id anyway; this keeps the
    customer honest as well.
    """
    user = await eval_user(diet="veg")
    turn = await make_turn(user["token"], session_id="session-stale")
    script(
        scripted_model,
        router=['{"action": "act"}'],
        agent=[
            tool_call("add_to_cart", {"dish_id": VEG_SAFE_DISH}, "c1"),
            tool_call("preview_order", {}, "c2"),
            tool_call("add_to_cart", {"dish_id": VEG_SAFE_DISH, "set_quantity": 2}, "c3"),
            AIMessage(content="I updated the cart, here is the new total."),
        ],
    )

    events = await drive(agent_graph, turn, message="add a masala dosa and then change my order to two")


    preview_mints = [
        data
        for event, data in events
        if event == "tool.end" and data["name"] == "preview_order" and data["status"] == "ok"
    ]
    assert len(preview_mints) == 2, "the stale confirmation must be replaced, not shown"
    card = last_of(events, "confirm.request")
    assert card["total_inr"] == VEG_DISH_PRICE_INR * 2
    assert card["item_count"] == 2


async def test_load_profile_aborts_a_thread_owned_by_another_caller(
    seeded_db: None,
    eval_user: Any,
    mcp_session_source: None,
    agent_graph: Any,
    scripted_model: Any,
    make_turn: Any,
) -> None:
    """Second line of defence: the graph itself refuses to write over another owner."""
    from app.agent.graph import thread_config
    from app.core.errors import AppError

    owner = await eval_user(diet="veg")
    stranger = await eval_user(diet="nonveg")
    script(scripted_model, router=['{"action": "act"}'], agent=[AIMessage(content="Hi.")])
    owned = await make_turn(owner["token"], session_id="session-owner-graph")
    await drive(agent_graph, owned, message="hello")

    intruder = await make_turn(stranger["token"], session_id="session-owner-graph")
    with pytest.raises(AppError) as refusal:
        async for _ in agent_graph.astream(
            {"messages": [HumanMessage(content="hello")]},
            thread_config("session-owner-graph", intruder),
            stream_mode=["custom"],
        ):
            pass

    assert refusal.value.code == "session_not_found"
