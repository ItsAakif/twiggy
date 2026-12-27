"""The Genie graph: read the caller, route the message, act, then confirm before place.

Why this shape (the design a walkthrough has to defend in three sentences):

1. ``load_profile`` is the only node that knows who is asking, and it takes the
   identity from the authenticated account, never from the message or the model.
2. ``router`` asks the model one structured question - act, clarify or refuse - and
   ``validate_route`` is a deterministic backstop that can turn an act into a
   clarification (a bare cart edit with an empty cart) or into a refusal (a request
   that names the caller's allergen or a forbidden diet), because a model can be
   wrong and the cheap case must not become an expensive mistake.
3. The irreversible step is split three ways: ``preview`` mints the confirmation id
   and emits it, ``confirm`` is the only node that interrupts and the only node that
   can resume into a yes, and ``place`` spends the confirmation id. Splitting them
   means a resume never mints a second confirmation and never places an order that
   the user did not just approve in the same exchange.

Splitting also fixes the INR 2000 rule in structure rather than in prose: when the
preview is above the threshold, ``confirm`` interrupts a second time with the
over-limit payload, so a single yes can never place a high value order.

What the graph does not do: no guardrail is enforced here. Allergens, diet, the
budget gate and the confirmation id are decided by app.guardrails and app.commerce
against database rows. A model that ignores every instruction above cannot add an
unsafe dish or place an order, because the tool call is refused on the server.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import re
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    RemoveMessage,
    ToolMessage,
)
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode
from langgraph.types import interrupt

from app.agent import prompts
from app.agent.llm import LlmGateway
from app.core.llm_quota import count_calls
from app.agent.state import (
    GenieState,
    ProfileSnapshot,
    RouteDecision,
    clarify_options,
)
from app.agent.tools_binding import TurnCapture, turn_of
from app.agent.usage import empty_usage, merge_usage, record_usage
from app.commerce import carts, orders, restaurants
from app.commerce.eta import dish_eta_minutes
from app.core import clock
from app.core.config import Settings
from app.core.errors import AppError
from app.core.logging import get_logger
from app.mcp_server.auth import mcp_session

logger = get_logger(__name__)

ORDER_HISTORY_LIMIT = 5
CONSTRAINT_CODES = frozenset(
    {
        "allergen_violation",
        "diet_violation",
        "restaurant_closed",
        "cart_empty",
        "budget_confirmation_required",
    }
)
BUDGET_NOTE = (
    "I have reached the number of steps I may take in one turn, so I stopped here. "
    "Ask me again and I will pick up from the current cart."
)
EMPTY_PREVIEW_NOTE = "There is nothing in the cart to confirm yet. What would you like to add?"

# A bare cart edit has no dish of its own, so with an empty cart it can only be
# answered with a question. These patterns are deliberately narrow: they must match
# "make it two" and never match a request that names a dish.
EDIT_PATTERNS = tuple(
    re.compile(pattern)
    for pattern in (
        r"\bmake (it|that|them) (\d+|two|three|four|double|twice)\b",
        r"\b(set|change) (the )?(quantity|qty) to \d+\b",
        r"\b(add|get|have) (me )?(one|two|three|\d+) more\b",
        r"\bone more\b",
        r"\banother one\b",
        r"\bdouble (it|that|them)\b",
        r"\b(remove|drop|delete) (one|it|that|them)\b",
        r"\b(two|three|four) of (that|them|it|those)\b",
        r"\bincrease (the )?quantity\b",
    )
)
MEAT_TOKENS = (
    "chicken",
    "mutton",
    "lamb",
    "beef",
    "pork",
    "fish",
    "prawn",
    "shrimp",
    "crab",
    "keema",
    "egg",
)
EGG_TOKENS = ("egg",)
NEGATION_TOKENS = (
    "no ",
    "not ",
    "without",
    "free",
    "avoid",
    "allergic",
    "allergy",
    "skip",
    "exclude",
    "dont",
    "don't",
)
CLARIFY_WITHOUT_DISH_OPTIONS = (
    "Search the menu for a dish",
    "Show my last order again",
    "Tell me the dish to add",
)


@dataclass(frozen=True)
class AgentRuntime:
    """Everything a chat turn needs: settings, the gateway and the compiled graph."""

    settings: Settings
    gateway: LlmGateway
    graph: CompiledStateGraph


def session_owner_tag(account: Any, session_id: str, settings: Settings) -> str:
    """An unforgeable ownership tag for one session, never the caller's id.

    Why: the session id comes from the client, so another caller could present the same
    one and append to a stranger's thread. The tag is an HMAC over the session id keyed
    by the deployment secret, so the checkpoint can prove the owner without storing any
    identifier, and guessing a session id buys nothing.
    """
    message = f"{account.user_id}:{session_id}".encode()
    return hmac.new(settings.jwt_secret.encode(), message, hashlib.sha256).hexdigest()[:32]


def thread_config(session_id: str, turn: TurnCapture | None = None) -> RunnableConfig:
    """The checkpoint thread for a session, plus the turn capture when there is one."""
    configurable: dict[str, Any] = {"thread_id": session_id}
    if turn is not None:
        configurable["turn"] = turn
    return {"configurable": configurable}


async def pending_interrupt(graph: CompiledStateGraph, session_id: str) -> Any | None:
    """The value of a parked interrupt for this session, or None for a fresh turn.

    Why read the checkpoint rather than a client flag: whether a turn is a resume is a
    server fact, so a client cannot make the agent skip the confirmation by claiming
    it already answered.
    """
    snapshot = await graph.aget_state(thread_config(session_id))
    interrupts = getattr(snapshot, "interrupts", ()) or ()
    if not interrupts:
        return None
    return interrupts[0].value


def build_graph(
    *,
    gateway: LlmGateway,
    settings: Settings,
    checkpointer: BaseCheckpointSaver | None = None,
) -> CompiledStateGraph:
    """Compile the graph once; every node resolves the caller from the run config."""
    max_model_calls = settings.agent_max_model_calls
    max_tool_calls = settings.agent_max_tool_calls

    async def load_profile_node(state: GenieState, config: RunnableConfig) -> dict[str, Any]:
        turn = _require_turn(config)
        expected_owner = session_owner_tag(turn.account, turn.session_id, turn.settings)
        recorded_owner = state.get("session_owner")
        if recorded_owner and not hmac.compare_digest(str(recorded_owner), expected_owner):
            # Why abort instead of overwriting: this node writes the owner tag, so without
            # the check a caller who guessed another session id would inherit the thread
            # and re-tag it as their own. The router checks first; this is the second line.
            raise AppError("session_not_found", "no chat session matches that id")
        profile = _profile_snapshot(turn)
        history, cart = await _read_turn_facts(turn)
        updates: dict[str, Any] = {
            "session_id": turn.session_id,
            "turn_id": turn.turn_id,
            "session_owner": expected_owner,
            "user_profile": profile.model_dump(),
            "order_history": history,
            "cart": cart,
            "route": None,
            "clarify_asked_this_turn": False,
            "pending_confirmation": None,
            "order_placed": None,
            "confirmation_decision": None,
            "tool_calls": 0,
            "model_calls": 0,
            "usage": empty_usage(gateway.model_name, gateway.provider),
            "usage_log": [],
            "usage_events": [],
            "errors": [],
            "finish_reason": None,
        }
        # Why carried over: "make it two" in a later turn refers to the dish added in
        # an earlier one, so the edit target outlives the turn while the confirmation
        # does not. A cart with exactly one line is an unambiguous fallback.
        previous = state.get("last_added_dish_id")
        updates["last_added_dish_id"] = previous or _single_dish_id(cart)
        return updates

    async def router_node(state: GenieState, config: RunnableConfig) -> dict[str, Any]:
        # The turn's captured context, not a fresh clock reading: the seeded search terms
        # were derived from that same object, so a turn that crossed a bucket boundary still
        # shows and searches one bucket.
        router_turn = turn_of(config)
        messages = prompts.build_router_messages(
            profile=state.get("user_profile"),
            cart=state.get("cart"),
            order_history=state.get("order_history"),
            recent_turns=list(state.get("messages") or []),
            message=_current_text(state),
            time_context=router_turn.time_context if router_turn else None,
        )
        started = time.perf_counter()
        reply = await gateway.structured_invoke(RouteDecision, messages)
        # Every provider request counts against the daily cap, retries included.
        await count_calls(len(reply.attempts) + reply.failures)
        duration_ms = int((time.perf_counter() - started) * 1000)
        # Every attempt that reached the provider is counted, and the failed attempts are
        # reported as retries so a rate limited run does not look like a cheaper run.
        records = [
            record_usage(
                message,
                node="router",
                provider=gateway.provider,
                model=gateway.model_name,
                duration_ms=duration_ms,
                retries=reply.retries,
            )
            for message in reply.attempts
        ]
        decision = reply.parsed
        if not isinstance(decision, RouteDecision):
            # Why a default rather than a failure: an unparseable route is a formatting
            # problem, and act is the safe default because validate_route still guards
            # the two cases that could go wrong.
            decision = RouteDecision(action="act", reason="route answer was not usable")
        elif not decision.reason:
            decision = decision.model_copy(update={"reason": "model route"})
        merged = state.get("usage")
        for record in records:
            merged = merge_usage(merged, record)
        return {
            "route": decision.as_state(),
            "model_calls": int(state.get("model_calls") or 0) + len(records),
            "usage": merged,
            "usage_log": [*(state.get("usage_log") or []), *(r.as_log() for r in records)],
            "usage_events": [record.as_event() for record in records],
        }

    def validate_route_node(state: GenieState) -> dict[str, Any]:
        return validate_route(state)

    async def agent_node(state: GenieState, config: RunnableConfig) -> dict[str, Any]:
        turn = _require_turn(config)
        model_calls = int(state.get("model_calls") or 0)
        if model_calls >= max_model_calls:
            # Why the model budget is checked here and the tool budget in the tool loop:
            # a model that has used its calls cannot answer at all, while a turn that has
            # used its tool calls still deserves one sentence explaining the stop.
            return {
                "messages": [AIMessage(content=BUDGET_NOTE)],
                "finish_reason": "max_turns",
            }
        tools = await turn.loaded_tools()
        bound = gateway.bind_tools(tools)
        note = prompts.turn_note(
            profile=state.get("user_profile"),
            cart=state.get("cart"),
            last_added_dish_id=state.get("last_added_dish_id"),
            order_history=state.get("order_history"),
            cart_warnings=(state.get("cart") or {}).get("warnings") or [],
            time_context=turn.time_context,
        )
        messages: list[BaseMessage] = [prompts.system_message(note), *state["messages"]]
        started = time.perf_counter()
        # Counted before the call so a provider error still counts as the request.
        await count_calls(1)
        reply = await bound.ainvoke(messages)
        duration_ms = int((time.perf_counter() - started) * 1000)
        message = reply if isinstance(reply, AIMessage) else AIMessage(content=str(reply))
        record = record_usage(
            message,
            node="agent",
            provider=gateway.provider,
            model=gateway.model_name,
            duration_ms=duration_ms,
        )
        return {
            "messages": [message],
            "model_calls": model_calls + 1,
            "usage": merge_usage(state.get("usage"), record),
            "usage_log": [*(state.get("usage_log") or []), record.as_log()],
            "usage_events": [record.as_event()],
        }

    async def tools_loop_node(state: GenieState, config: RunnableConfig) -> dict[str, Any]:
        turn = _require_turn(config)
        tools = await turn.loaded_tools()
        last = (state.get("messages") or [None])[-1]
        calls = list(getattr(last, "tool_calls", None) or [])
        if turn.tool_calls >= max_tool_calls:
            # Why refuse every call of this message: the tool loop pairs each call with
            # exactly one tool message, so a partial answer would leave the thread in a
            # shape the next model call cannot read.
            exhausted = [
                ToolMessage(
                    content=json.dumps(
                        {
                            "ok": False,
                            "error": {
                                "code": "turn_budget_exhausted",
                                "message": (
                                    "this turn has used its tool call budget; answer with "
                                    "what you already know"
                                ),
                                "alternatives": [],
                            },
                        }
                    ),
                    tool_call_id=str(call.get("id")),
                    name=str(call.get("name")),
                )
                for call in calls
            ]
            return {"messages": exhausted, "finish_reason": "max_turns"}
        node = ToolNode(tools)
        produced = await node.ainvoke({"messages": [last]}, config)
        updates: dict[str, Any] = {
            "messages": list(produced.get("messages") or []),
            "tool_calls": turn.tool_calls,
        }
        if turn.cart is not None:
            updates["cart"] = turn.cart
        updates["last_added_dish_id"] = turn.last_added_dish_id
        if turn.pending_confirmation is not None:
            updates["pending_confirmation"] = turn.pending_confirmation
        if turn.rejections:
            merged = state.get("errors") or []
            fresh = turn.rejections[turn.merged_rejections :]
            turn.merged_rejections = len(turn.rejections)
            updates["errors"] = [*merged, *fresh]
        return updates

    async def preview_node(state: GenieState, config: RunnableConfig) -> dict[str, Any]:
        turn = _require_turn(config)
        confirmation = state.get("pending_confirmation")
        current_hash, eta_minutes = await _cart_snapshot(turn)
        stale = _confirmation_usable(confirmation) and not _hash_matches(confirmation, current_hash)
        if not _confirmation_usable(confirmation) or stale:
            # Why a fallback mint: the normal path is the model calling preview_order, and
            # this node would otherwise have nothing to show. It also covers the stale
            # case, a model that edited the cart after previewing: the hash no longer
            # matches, so the card on screen would be a total the customer never saw.
            # Minting here cannot repeat a resume, because a resume starts at confirm.
            payload = await turn.call("preview_order", {})
            confirmation = turn.pending_confirmation
            if not confirmation:
                note = _error_note(payload) or EMPTY_PREVIEW_NOTE
                return {
                    "pending_confirmation": None,
                    "errors": [*(state.get("errors") or []), *_fresh_rejections(turn, state)],
                    "messages": [AIMessage(content=note)],
                }
            eta_minutes = await _estimate_eta(turn, confirmation.get("restaurant_id"))
        enriched = dict(confirmation)
        enriched["eta_minutes"] = eta_minutes
        _write({"kind": "confirm.request", "data": _confirm_request(enriched)})
        return {"pending_confirmation": enriched}

    async def confirm_node(state: GenieState, config: RunnableConfig) -> dict[str, Any]:
        _require_turn(config)
        confirmation = state.get("pending_confirmation") or {}
        if not _confirmation_usable(confirmation):
            return {"confirmation_decision": None}
        first = interrupt(_interrupt_payload(confirmation, round_index=1))
        decision = _decision_of(first)
        text = _text_of_decision(first)
        if decision == "yes" and confirmation.get("over_2000"):
            # Second, distinct prompt: a high value total needs a second explicit yes,
            # and no ack parameter exists on the server, so the gate lives here.
            # Why the request is written before the interrupt: the client needs a card to
            # click while the run is parked. A resume that answers this same interrupt
            # re-runs the node and writes it once more, which the client treats as an
            # update of the same card, and any cart edit then invalidates it.
            _write(
                {
                    "kind": "confirm.request",
                    "data": _confirm_request(confirmation, over_limit_round=True),
                }
            )
            second = interrupt(_interrupt_payload(confirmation, round_index=2))
            decision = _decision_of(second)
            text = _text_of_decision(second) or text
        # The thread keeps the customer's own words, which is what a later turn reads.
        said = text or {"yes": "yes", "edit": "change that"}.get(decision, "no")
        messages: list[BaseMessage] = [HumanMessage(content=said)]
        if decision == "yes":
            return {"confirmation_decision": "yes", "messages": messages}
        if decision == "edit":
            return {
                "confirmation_decision": "edit",
                "pending_confirmation": None,
                "messages": messages,
            }
        # Why the decline is acknowledged in prose: the customer just said no to a card,
        # so silence would read as a failure. Nothing is placed and the cart stays.
        messages.append(
            AIMessage(
                content=(
                    "Understood, I have not placed the order. The cart is still there "
                    "whenever you want it."
                )
            )
        )
        return {
            "confirmation_decision": "no",
            "pending_confirmation": None,
            "messages": messages,
        }

    async def place_node(state: GenieState, config: RunnableConfig) -> dict[str, Any]:
        turn = _require_turn(config)
        confirmation = state.get("pending_confirmation") or {}
        confirmation_id = str(confirmation.get("confirmation_id") or "")
        payload = await turn.call("place_order", {"confirmation_id": confirmation_id})
        if payload.get("ok") is False or not turn.order_placed:
            error = payload.get("error") or {}
            note = _refusal_from_error(error) or (
                "I could not place this order. The cart may have changed, so please "
                "confirm the updated total once more."
            )
            # Why the code decides the finish reason: a constraint refusal ended the
            # turn as a refusal, while a mismatched or expired confirmation is a normal
            # answer that asks the customer to confirm the new total.
            refused = str(error.get("code") or "") in CONSTRAINT_CODES
            return {
                "pending_confirmation": None,
                "errors": [*(state.get("errors") or []), *_fresh_rejections(turn, state)],
                "messages": [AIMessage(content=note)],
                "finish_reason": "refused" if refused else "answered",
            }
        placed = turn.order_placed
        _write({"kind": "order.placed", "data": _order_placed(placed)})
        # Why after order.placed: the milestone closes the confirmation card, and the cart
        # panel is driven independently by cart.updated, so the client needs the new empty
        # cart rather than the one it approved. The server opened a fresh cart on placing.
        placed_cart = await _fresh_cart(turn)
        if placed_cart is not None:
            _write({"kind": "cart.updated", "data": {"cart": placed_cart, "cause": "placed"}})
        return {
            "order_placed": placed,
            "pending_confirmation": None,
            "messages": [
                AIMessage(
                    content=(
                        f"Order placed with {placed.get('restaurant_name') or 'the restaurant'} "
                        f"for INR {placed.get('total_inr')}. It should arrive in about "
                        f"{placed.get('eta_minutes')} minutes. I will not place anything "
                        "else without your confirmation."
                    )
                )
            ],
            "finish_reason": "order_placed",
        }

    async def clarify_node(state: GenieState, config: RunnableConfig) -> dict[str, Any]:
        _require_turn(config)
        route = state.get("route") or {}
        if state.get("clarify_asked_this_turn"):
            return {
                "messages": [
                    AIMessage(
                        content=(
                            "I asked one question already, so let me not ask another. Tell me "
                            "the dish or the restaurant and I will continue."
                        )
                    )
                ],
                "finish_reason": "clarify",
            }
        question = str(route.get("question") or "").strip()
        options = [str(option) for option in (route.get("options") or [])][:4]
        if len(options) < 2:
            options = list(CLARIFY_WITHOUT_DISH_OPTIONS[:3])
        question_id = f"q_{uuid.uuid4().hex[:12]}"
        _write(
            {
                "kind": "clarify",
                "data": {
                    "question_id": question_id,
                    "question": question,
                    "options": clarify_options(question_id, options),
                    "allow_free_text": True,
                },
            }
        )
        return {
            "messages": [AIMessage(content=question)],
            "clarify_asked_this_turn": True,
            "finish_reason": "clarify",
        }

    async def refuse_node(state: GenieState, config: RunnableConfig) -> dict[str, Any]:
        _require_turn(config)
        return {
            "messages": [AIMessage(content=_refusal_text(state))],
            "finish_reason": "refused",
        }

    graph = StateGraph(GenieState)
    graph.add_node("load_profile", load_profile_node)
    graph.add_node("router", router_node)
    graph.add_node("validate_route", validate_route_node)
    graph.add_node("agent", agent_node)
    graph.add_node("tools_loop", tools_loop_node)
    graph.add_node("preview", preview_node)
    graph.add_node("confirm", confirm_node)
    graph.add_node("place", place_node)
    graph.add_node("clarify", clarify_node)
    graph.add_node("refuse", refuse_node)

    graph.add_edge(START, "load_profile")
    graph.add_edge("load_profile", "router")
    graph.add_edge("router", "validate_route")
    graph.add_conditional_edges(
        "validate_route",
        route_after_validate,
        {"act": "agent", "clarify": "clarify", "refuse": "refuse"},
    )
    graph.add_conditional_edges(
        "agent",
        route_after_agent,
        {"tools_loop": "tools_loop", "preview": "preview", "refuse": "refuse", END: END},
    )
    graph.add_edge("tools_loop", "agent")
    graph.add_edge("preview", "confirm")
    graph.add_conditional_edges(
        "confirm",
        route_after_confirm,
        {"place": "place", "agent": "agent", END: END},
    )
    graph.add_edge("place", END)
    graph.add_edge("clarify", END)
    graph.add_edge("refuse", END)
    return graph.compile(checkpointer=checkpointer)


def route_after_validate(state: GenieState) -> str:
    """Send the turn to acting, to one question, or to a refusal."""
    action = (state.get("route") or {}).get("action")
    return action if action in {"clarify", "refuse"} else "act"


def route_after_agent(state: GenieState) -> str:
    """Decide what follows the model's last answer.

    Order matters: a tool call continues the loop, a fresh confirmation goes to the
    gate, and a turn that only produced a constraint rejection but no prose is answered
    by the refusal node so the server's alternatives always reach the user.
    """
    messages = state.get("messages") or []
    last = messages[-1] if messages else None
    if isinstance(last, AIMessage) and last.tool_calls:
        return "tools_loop"
    if _confirmation_usable(state.get("pending_confirmation")) and not state.get("order_placed"):
        return "preview"
    if _needs_refusal_answer(state):
        return "refuse"
    return END


def route_after_confirm(state: GenieState) -> str:
    """Place only on an explicit yes; an edit goes back to the agent, anything else ends."""
    decision = state.get("confirmation_decision")
    if decision == "yes":
        return "place"
    if decision == "edit":
        return "agent"
    return END


def validate_route(state: GenieState) -> dict[str, Any]:
    """The deterministic backstop between the router's opinion and the tools.

    Three rules, all in code and all testable without a model:

    - one clarifying question per turn, so a route cannot ask twice;
    - a bare cart edit with an empty cart becomes a clarification, because the request
      names no dish and "make it two" of nothing is not an order;
    - a request that names the caller's own allergen, or meat while the caller is veg
      or jain, becomes a refusal that names the constraint.
    """
    route = _route_from_state(state)
    action = route.action
    text = _current_text(state).lower()
    if action == "clarify" and state.get("clarify_asked_this_turn"):
        action = "act"
        route = RouteDecision(action="act", reason="a clarifying question was already asked")
    if action == "act":
        if _is_bare_edit(text) and _cart_is_empty(state):
            route = RouteDecision(
                action="clarify",
                reason="a bare cart edit with an empty cart names no dish",
                question="Which dish should I add, or shall I search for you?",
                options=list(CLARIFY_WITHOUT_DISH_OPTIONS),
            )
            action = "clarify"
        else:
            conflict = _constraint_conflict(state, text)
            if conflict is not None:
                route = RouteDecision(
                    action="refuse",
                    reason="the request conflicts with the caller's profile",
                    refusal_reason=conflict,
                )
                action = "refuse"
    updates: dict[str, Any] = {"route": route.as_state()}
    if action != "act":
        # Why drop pending work: a turn that will not act must not carry a confirmation
        # or a half finished tool call into the next model call.
        updates.update(_clear_queued_work(state))
    return updates


def _route_from_state(state: GenieState) -> RouteDecision:
    """Read the router's answer, replacing an unusable one with a safe default."""
    raw = state.get("route") or {}
    try:
        return RouteDecision.model_validate(raw)
    except ValueError:
        return RouteDecision(action="act", reason="route answer was not usable")


def _clear_queued_work(state: GenieState) -> dict[str, Any]:
    """Drop a parked confirmation and any assistant tool call that never got a result."""
    updates: dict[str, Any] = {"pending_confirmation": None}
    messages = list(state.get("messages") or [])
    answered = {
        str(getattr(message, "tool_call_id", ""))
        for message in messages
        if isinstance(message, ToolMessage)
    }
    orphans = [
        message
        for message in messages
        if isinstance(message, AIMessage)
        and message.tool_calls
        and any(str(call.get("id")) not in answered for call in message.tool_calls)
    ]
    if orphans:
        updates["messages"] = [
            RemoveMessage(id=str(message.id)) for message in orphans if message.id
        ]
    return updates


def _needs_refusal_answer(state: GenieState) -> bool:
    """True when a constraint refusal happened and the model said nothing useful."""
    errors = state.get("errors") or []
    if not any(error.get("code") in CONSTRAINT_CODES for error in errors):
        return False
    messages = state.get("messages") or []
    last = messages[-1] if messages else None
    if not isinstance(last, AIMessage):
        return True
    content = last.content if isinstance(last.content, str) else str(last.content or "")
    return not content.strip()


def _refusal_text(state: GenieState) -> str:
    """Explain the constraint that stopped the turn and offer what the server offered."""
    route = state.get("route") or {}
    errors = [
        error for error in (state.get("errors") or []) if error.get("code") in CONSTRAINT_CODES
    ]
    if errors:
        return _refusal_from_error(errors[-1]) or "I cannot do that with the current profile."
    reason = str(route.get("refusal_reason") or "").strip()
    if reason:
        return f"I cannot help with that: {reason}. I can look for something that fits instead."
    return (
        "I cannot help with that request as it stands. Tell me what you would prefer "
        "and I will look for something that fits your profile."
    )


def _refusal_from_error(error: dict[str, Any]) -> str:
    """One sentence naming the refusal plus the server's alternatives, if any."""
    code = str(error.get("code") or "")
    message = str(error.get("message") or "").strip()
    alternatives = [str(item) for item in (error.get("alternatives") or []) if str(item).strip()]
    if code == "allergen_violation":
        head = f"That dish is not safe for you: {message or 'it contains one of your allergens'}."
    elif code == "diet_violation":
        head = f"That dish does not fit your diet: {message or 'it is not allowed for you'}."
    elif code == "restaurant_closed":
        head = f"That kitchen cannot take orders right now: {message or 'it is closed'}."
    elif code == "cart_empty":
        head = "There is nothing in the cart to confirm yet."
    elif code == "budget_confirmation_required":
        head = "That total needs a second confirmation before it can be placed."
    elif message:
        head = f"I could not do that: {message}"
    else:
        head = "I could not do that."
    if alternatives:
        return head + " These would work: " + ", ".join(alternatives[:3]) + "."
    return head + " I can search for a safe alternative if you like."


def _error_note(payload: dict[str, Any]) -> str:
    """A short explanation for a refused direct call, or an empty string."""
    error = payload.get("error") if isinstance(payload, dict) else None
    if not isinstance(error, dict):
        return ""
    return _refusal_from_error(error)


def _confirm_request(
    confirmation: dict[str, Any], *, over_limit_round: bool = False
) -> dict[str, Any]:
    """The confirm.request payload, in the frozen shape, from a minted confirmation."""
    over_2000 = bool(confirmation.get("over_2000"))
    payload = {
        "confirmation_id": str(confirmation.get("confirmation_id") or ""),
        "items": list(confirmation.get("items") or []),
        "item_count": int(confirmation.get("item_count") or 0),
        "subtotal_inr": int(confirmation.get("subtotal_inr") or 0),
        "delivery_fee_inr": int(confirmation.get("delivery_fee_inr") or 0),
        "total_inr": int(confirmation.get("total_inr") or 0),
        "currency": str(confirmation.get("currency") or "INR"),
        "eta_minutes": int(confirmation.get("eta_minutes") or 0),
        "over_2000": over_2000,
        "requires_ack": over_2000,
        "expires_at": confirmation.get("expires_at"),
        "restaurant_id": confirmation.get("restaurant_id"),
        "restaurant_name": confirmation.get("restaurant_name"),
        "warnings": list(confirmation.get("warnings") or []),
    }
    if over_limit_round:
        payload["over_limit_round"] = True
    return payload


def _interrupt_payload(confirmation: dict[str, Any], *, round_index: int) -> dict[str, Any]:
    """What the checkpoint parks while it waits for the user's decision."""
    payload = _confirm_request(confirmation)
    payload["round"] = round_index
    payload["kind"] = "confirm" if round_index == 1 else "over_limit"
    return payload


def _order_placed(placed: dict[str, Any]) -> dict[str, Any]:
    """The order.placed payload in the frozen shape."""
    return {
        "order_id": str(placed.get("order_id") or ""),
        "status": "PLACED",
        "total_inr": int(placed.get("total_inr") or 0),
        "currency": str(placed.get("currency") or "INR"),
        "eta_minutes": int(placed.get("eta_minutes") or 0),
        "estimated_delivery_at": placed.get("estimated_delivery_at"),
        "restaurant_name": placed.get("restaurant_name") or "",
        "tracking_url": None,
    }


def _decision_of(value: Any) -> str:
    """Read a resume value as one of yes, no or edit, defaulting to no."""
    if isinstance(value, dict):
        decision = str(value.get("decision") or "").strip().lower()
        return decision if decision in {"yes", "no", "edit"} else "no"
    if isinstance(value, str) and value.strip().lower() in {"yes", "no", "edit"}:
        return value.strip().lower()
    return "no"


def _text_of_decision(value: Any) -> str:
    """The user's own words from the resume payload, for the thread history."""
    if isinstance(value, dict):
        return str(value.get("text") or "").strip()
    return str(value or "").strip()


def _confirmation_usable(confirmation: Any) -> bool:
    """A confirmation is usable when it has an id and has not expired.

    Why check the clock here: a parked confirmation that outlived its five minutes would
    otherwise be shown as if it could still be placed, and the user would be told yes
    only to be refused by the server. Re-minting is the honest answer.
    """
    if not isinstance(confirmation, dict):
        return False
    if not str(confirmation.get("confirmation_id") or "").strip():
        return False
    expires_at = confirmation.get("expires_at")
    if isinstance(expires_at, str) and expires_at.strip():
        try:
            moment = dt.datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
        except ValueError:
            return True
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=dt.UTC)
        return moment > clock.now()
    return True


def _single_dish_id(cart: dict[str, Any] | None) -> str | None:
    """The one dish in a one line cart, as the edit target for the next turn."""
    items = (cart or {}).get("items") or []
    if len(items) == 1 and isinstance(items[0].get("dish_id"), str):
        return items[0]["dish_id"]
    return None


def _cart_is_empty(state: GenieState) -> bool:
    cart = state.get("cart") or {}
    items = cart.get("items") or []
    return bool(cart.get("is_empty", not items)) or not items


def _is_bare_edit(text: str) -> bool:
    """Whether the message only edits an existing line, without naming a dish."""
    return any(pattern.search(text) for pattern in EDIT_PATTERNS)


def _constraint_conflict(state: GenieState, text: str) -> str | None:
    """The profile conflict a message names, if it names one plainly.

    This is a backstop for the router, not a guardrail: it only fires on a message that
    plainly asks for the caller's own allergen or for meat while they are veg or jain,
    and it stays quiet when the message also says "no", "without" or "allergy", because
    a constraint statement is not a request.
    """
    if _has_negation(text):
        return None
    profile = state.get("user_profile") or {}
    diet = str(profile.get("diet") or "nonveg")
    if diet in {"veg", "jain"}:
        for token in MEAT_TOKENS:
            if token in text:
                return f"your profile is {diet}, so dishes with {token} are not available to you"
    elif diet == "eggetarian":
        for token in MEAT_TOKENS:
            if token in text and token not in EGG_TOKENS:
                return f"your profile is eggetarian, so dishes with {token} are not available to you"
    for allergen in profile.get("allergens") or []:
        name = str(allergen).strip().lower()
        if name and name in text:
            return f"that dish contains {name}, which is on your allergen list"
    return None


def _has_negation(text: str) -> bool:
    return any(token in text for token in NEGATION_TOKENS)


def _current_text(state: GenieState) -> str:
    """The newest customer message, which is the message this turn is about."""
    for message in reversed(state.get("messages") or []):
        if isinstance(message, HumanMessage):
            content = message.content
            return content if isinstance(content, str) else str(content or "")
    return ""


def _profile_snapshot(turn: TurnCapture) -> ProfileSnapshot:
    """The safe projection of the account: no identity fields reach a prompt."""
    account = turn.account
    return ProfileSnapshot(
        diet=account.diet,
        allergens=[str(item) for item in account.allergens],
        city=account.city,
        address_line=account.address_line or "",
        default_budget_inr=account.default_budget_inr,
        display_name=account.display_name,
    )


async def _read_turn_facts(
    turn: TurnCapture,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """The cart mirror and the caller's recent orders, read from the database.

    Why here rather than through a tool: these are the assistant's own context, not
    something the customer asked for, and a tool call would show up in the trace as if
    the user had requested history. G2 lives on this read: repeats are offered from it
    and still go through add_to_cart, so every guardrail applies to them.
    """
    user = turn.account.commerce_context()
    try:
        async with mcp_session() as session:
            cart = await carts.get_cart(session, user=user)
            recent = await orders.list_orders(session, user=user, limit=ORDER_HISTORY_LIMIT)
    except Exception as exc:  # noqa: BLE001 - context is best effort, the turn continues
        logger.warning("agent.facts_unavailable", extra={"error": type(exc).__name__})
        return [], None
    history = [
        {
            "order_id": str(order.order_id),
            "restaurant_name": order.restaurant_name,
            "dishes": [f"{item.name} x{item.quantity}" for item in order.items],
            "total_inr": order.total_inr,
            "placed_at": order.placed_at.isoformat(),
            "status": order.status,
        }
        for order in recent
    ]
    return history, cart.model_dump(mode="json")


def _hash_matches(confirmation: dict[str, Any] | None, current_hash: str | None) -> bool:
    """Whether the minted confirmation still describes the cart as it stands.

    Why compare the hash: an id plus an expiry says nothing about the total, so a model
    that edited the cart after previewing would otherwise show a card for the old total.
    The server refuses such a place with confirmation_cart_mismatch, but the customer
    must not be asked to approve a number that is no longer true.
    """
    if not isinstance(confirmation, dict):
        return False
    recorded = str(confirmation.get("cart_hash") or "")
    if not recorded or current_hash is None:
        return True
    return recorded == str(current_hash)


async def _cart_snapshot(turn: TurnCapture) -> tuple[str | None, int]:
    """The cart's current hash and the arrival estimate, read in one session.

    Why one read: both facts come from the same rows, and a preview must not price a cart
    that changed between two reads.
    """
    user = turn.account.commerce_context()
    try:
        async with mcp_session() as session:
            cart = await carts.load_active_cart(session, user=user)
            if cart is None or cart.restaurant_id is None:
                return None, 0
            lines = await carts.load_cart_lines(session, cart.cart_id)
            if not lines:
                return None, 0
            restaurant = await restaurants.load_restaurant_row(session, cart.restaurant_id)
            digest = carts.cart_hash(cart.restaurant_id, lines)
            max_prep = max(line.prep_minutes for line in lines)
            eta = dish_eta_minutes(max_prep, restaurant.lat, restaurant.lng, user.lat, user.lng)
            return digest, eta
    except Exception as exc:  # noqa: BLE001 - a preview must not crash on a read problem
        logger.warning("agent.cart_snapshot_unavailable", extra={"error": type(exc).__name__})
        return None, 0


async def _fresh_cart(turn: TurnCapture) -> dict[str, Any] | None:
    """The cart as it stands after a placed order, for the panel to render."""
    user = turn.account.commerce_context()
    try:
        async with mcp_session() as session:
            view = await carts.get_cart(session, user=user)
    except Exception as exc:  # noqa: BLE001 - the order is placed; the panel can resync
        logger.warning("agent.cart_unavailable", extra={"error": type(exc).__name__})
        return None
    return view.model_dump(mode="json")


async def _estimate_eta(turn: TurnCapture, restaurant_id: Any) -> int:
    """The arrival estimate for the cart, computed the way place_order computes it.

    Why recompute instead of reading the confirmation: the confirmation snapshot holds
    prices, not prep times, and an order ETA is the slowest dish plus one travel leg.
    Zero means unknown, which the confirm card renders as "no estimate" rather than a
    made up number.
    """
    user = turn.account.commerce_context()
    try:
        async with mcp_session() as session:
            cart = await carts.load_active_cart(session, user=user)
            if cart is None or cart.restaurant_id is None:
                return 0
            lines = await carts.load_cart_lines(session, cart.cart_id)
            if not lines:
                return 0
            restaurant = await restaurants.load_restaurant_row(session, cart.restaurant_id)
    except Exception as exc:  # noqa: BLE001 - an estimate is never worth failing a turn
        logger.warning("agent.eta_unavailable", extra={"error": type(exc).__name__})
        return 0
    if restaurant_id is not None and str(restaurant_id) != restaurant.restaurant_id:
        return 0
    max_prep = max(line.prep_minutes for line in lines)
    return dish_eta_minutes(max_prep, restaurant.lat, restaurant.lng, user.lat, user.lng)


def _fresh_rejections(turn: TurnCapture, state: GenieState) -> list[dict[str, Any]]:
    """The rejections this turn has not merged into the state yet."""
    fresh = list(turn.rejections[turn.merged_rejections :])
    turn.merged_rejections = len(turn.rejections)
    return fresh


def _require_turn(config: RunnableConfig | None) -> TurnCapture:
    """The turn capture, or a clear failure: a node cannot run without a caller."""
    turn = turn_of(config)
    if turn is None:
        raise RuntimeError("the agent graph requires a turn capture in the run config")
    return turn


def _write(event: dict[str, Any]) -> None:
    """Send one custom event to the stream, tolerating a run without a stream."""
    try:
        writer = get_stream_writer()
    except Exception:  # noqa: BLE001 - outside a graph run there is nothing to write to
        return
    if writer is None:
        return
    try:
        writer(event)
    except Exception:  # noqa: BLE001 - a closed stream must not break the turn
        return


def _psycopg_dsn(database_url: str) -> str:
    """The plain libpq connection string psycopg wants, from the SQLAlchemy URL."""
    return database_url.replace("postgresql+psycopg://", "postgresql://", 1)


@asynccontextmanager
async def open_agent_runtime(
    settings: Settings,
    *,
    gateway: LlmGateway | None = None,
    checkpointer: BaseCheckpointSaver | None = None,
) -> AsyncIterator[AgentRuntime]:
    """Build the runtime, with the checkpoint store the settings ask for.

    Why a context manager: the Postgres saver owns a connection pool that has to be
    closed on shutdown, and the lifespan enters this exactly like it enters the MCP
    session manager.
    """
    resolved_gateway = gateway or LlmGateway(settings)
    if checkpointer is not None:
        yield AgentRuntime(
            settings=settings,
            gateway=resolved_gateway,
            graph=build_graph(
                gateway=resolved_gateway, settings=settings, checkpointer=checkpointer
            ),
        )
        return
    if settings.checkpointer == "memory":
        yield AgentRuntime(
            settings=settings,
            gateway=resolved_gateway,
            graph=build_graph(
                gateway=resolved_gateway, settings=settings, checkpointer=InMemorySaver()
            ),
        )
        return
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

    async with AsyncPostgresSaver.from_conn_string(
        _psycopg_dsn(settings.database_url)
    ) as saver:
        # Why setup here: the checkpoint tables are an operational concern of the agent,
        # not part of the commerce schema that alembic owns.
        await saver.setup()
        yield AgentRuntime(
            settings=settings,
            gateway=resolved_gateway,
            graph=build_graph(gateway=resolved_gateway, settings=settings, checkpointer=saver),
        )
