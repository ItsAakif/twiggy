"""Binding the eight MCP tools into LangChain tools the agent can call.

Why two transports behind one interface: the deployed agent must use the same /mcp
server an external assistant uses, which is the claim the project makes and the path
the evals exercise. Tests need the same eight tools without a socket, so the
in-process transport calls the identical tool functions with the caller bound the way
the middleware binds it. Both wrap each result in the same event shaping, so the
stream looks the same whichever transport ran.

Why the wrapper emits the trace: tool.start, tool.end and cart.updated must be
written while the tool runs, not reconstructed afterwards from a state diff, and this
is the one place that sees both the arguments and the typed result. A rejected result
(ok false) is turned into a tool message carrying the error code, the message and the
server's alternatives, so the model can offer a safe alternative instead of inventing
one.

What is enforced here, in code rather than in a prompt: a place_order call that comes
from the model is refused. The order path is preview -> interrupt -> user yes -> the
place node, so the model can never place an order on its own initiative; the
confirmation id stays in graph state and the server still validates it.
"""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from langchain_core.runnables import RunnableConfig
from langchain_core.runnables.config import ensure_config
from langchain_core.tools import BaseTool, StructuredTool
from langgraph.config import get_stream_writer
from pydantic import BaseModel

from app.agent import timeofday
from app.agent.prompts import clip, fence
from app.core.config import Settings
from app.core.logging import get_logger
from app.core.security import Account, create_access_token
from app.mcp_server import tools as mcp_tools
from app.mcp_server.auth import bound_account
from app.mcp_server.tools import TOOL_SPECS, ToolSpec

logger = get_logger(__name__)

TOOL_NAMES: tuple[str, ...] = (
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
)
PLACE_ORDER = "place_order"
MCP_SERVER_KEY = "twiggy"
# The internally minted token only has to outlive one turn; a short life keeps a leak
# from being useful for long.
AGENT_TOKEN_TTL_MINUTES = 15
ARG_TEXT_LIMIT = 200
BRIEF_LIMIT = 300
SUMMARY_LIMIT = 160
GRAPH_TOOL_SOURCE = "graph"
# Tools whose payload carries free text written by the restaurant, not by Twiggy.
FENCED_TOOLS = frozenset({"get_menu", "search_restaurants"})
# Only these tools change the cart, so only they may report a cart mutation.
CART_TOOLS = frozenset({"add_to_cart", "place_order"})

SPECS: dict[str, ToolSpec] = {spec.name: spec for spec in TOOL_SPECS}

# Test seam: point the MCP transport at an in-process ASGI app instead of loopback.
# Production leaves it None and the adapter builds its own client.
http_client_factory: Any = None


@dataclass
class TurnCapture:
    """What one turn knows outside the checkpoint: caller, budgets and tool facts.

    Why not in the state: the account holds an identity and the tool objects hold
    clients, neither of which belongs in a checkpoint, and a resumed turn must be
    handed the same caller rather than reading one back from storage.
    """

    account: Account
    session_id: str
    turn_id: str
    settings: Settings
    tool_calls: int = 0
    cart: dict[str, Any] | None = None
    last_added_dish_id: str | None = None
    # Dish hits from this turn's catalogue searches, in call order, deduplicated
    # by dish_id. Turn scoped like the other capture facts: the router attaches
    # them to the answer's message.end so the client can render suggestion
    # cards. Additive contract field - clients that do not know it ignore it.
    suggested_dishes: list[dict[str, Any]] = field(default_factory=list)
    pending_confirmation: dict[str, Any] | None = None
    order_placed: dict[str, Any] | None = None
    rejections: list[dict[str, Any]] = field(default_factory=list)
    # Search terms a vague suggestion turn may seed into a catalogue search, in bucket
    # priority order. Empty means this turn is not a suggestion turn, or that it resumed a
    # parked confirmation whose message was a yes or a no. Turn scoped on purpose: it lives
    # here beside the account rather than in the checkpoint, so no stored thread changes
    # shape and no migration is needed.
    suggestion_terms: tuple[str, ...] = ()
    # The local time and bucket captured once when the turn was created, so the two prompt
    # contexts and the seeded terms all describe the same moment even if the turn runs across
    # a bucket boundary. Turn scoped like the terms: no stored thread changes shape.
    time_context: dict[str, Any] | None = None
    # How many rejections the graph has already merged into its state, so a loop does
    # not append the same refusal twice.
    merged_rejections: int = 0
    tools: list[BaseTool] | None = None

    @property
    def transport(self) -> str:
        return self.settings.agent_tool_transport

    async def loaded_tools(self) -> list[BaseTool]:
        """Load the eight tools once per turn; the MCP transport pays one handshake."""
        if self.tools is None:
            self.tools = await load_tools(self.account, self.settings)
        return self.tools

    def config(self, *, source: str = GRAPH_TOOL_SOURCE) -> RunnableConfig:
        """The runnable config a direct node call passes into a tool.

        Why merge the ambient config instead of building a fresh one: the graph's stream
        writer travels in the inherited configurable dict, so a config that replaced it
        would make get_stream_writer answer None and the tool.start, tool.end and
        cart.updated events of a node initiated call would be silently lost from the
        trace. ToolNode passes the graph config through, and these calls must look
        identical to a model initiated one.
        """
        ambient = ensure_config()
        configurable = {
            **(ambient.get("configurable") or {}),
            "turn": self,
            "tool_source": source,
        }
        return {**ambient, "configurable": configurable}

    async def call(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        """Call one tool from a node (preview, place) and return its typed payload."""
        tools = await self.loaded_tools()
        tool = next((entry for entry in tools if entry.name == name), None)
        if tool is None:
            raise KeyError(f"tool {name} is not bound")
        raw = await tool.ainvoke(arguments or {}, self.config())
        return json.loads(raw) if isinstance(raw, str) else dict(raw)


def turn_of(config: RunnableConfig | None) -> TurnCapture | None:
    """The turn capture travelling with this run, if there is one.

    Why tolerate None: a tool exercised directly by a unit test still has to answer,
    it just has no turn to report events into.
    """
    configurable = (config or {}).get("configurable") or {}
    turn = configurable.get("turn")
    return turn if isinstance(turn, TurnCapture) else None


async def load_tools(account: Account, settings: Settings) -> list[BaseTool]:
    """Bind the eight tools for this caller over the configured transport."""
    if settings.agent_tool_transport == "inprocess":
        return _inprocess_tools(account)
    return await _mcp_tools(account, settings)


def _inprocess_tools(account: Account) -> list[BaseTool]:
    """Wrap the same eight tool coroutines the MCP server publishes."""
    return [_wrap_inprocess(name, account) for name in TOOL_NAMES]


def _wrap_inprocess(name: str, account: Account) -> BaseTool:
    """One tool, calling the module function with this caller bound.

    The FastMCP context argument is None because the identity travels in the context
    variable that bound_account sets, which is the path a direct tool test already
    uses. Nothing about the tool changes: same function, same typed result.
    """
    spec = SPECS[name]
    fn = getattr(mcp_tools, name)

    async def _call(config: RunnableConfig = None, **kwargs: Any) -> str:
        turn = turn_of(config)
        call_id = _call_id()
        started = time.perf_counter()
        blocked = _blocked_order(name, config)
        if blocked is not None:
            _emit_start(turn, name, call_id, kwargs)
            return _emit(turn, name, call_id, kwargs, blocked, started=started)

        async def attempt(arguments: dict[str, Any]) -> dict[str, Any]:
            with bound_account(account):
                result = await fn(None, **arguments)
            if isinstance(result, BaseModel):
                return result.model_dump(mode="json")
            return dict(result)

        kwargs = await _seed_suggestion_query(
            name=name, arguments=kwargs, turn=turn, call=attempt
        )
        _emit_start(turn, name, call_id, kwargs)
        try:
            payload = await attempt(kwargs)
        except Exception as exc:  # noqa: BLE001 - a tool failure must not kill the turn
            return _emit_failure(turn, name, call_id, kwargs, started, exc)
        return _emit(turn, name, call_id, kwargs, payload, started=started)

    return StructuredTool(
        name=name,
        description=spec.description,
        args_schema=spec.input_model,
        coroutine=_call,
        response_format="content",
    )


async def _mcp_tools(account: Account, settings: Settings) -> list[BaseTool]:
    """Dial the real /mcp endpoint with a short lived token for this same user."""
    from langchain_mcp_adapters.client import MultiServerMCPClient

    token = create_access_token(
        account.user_id, ttl_minutes=AGENT_TOKEN_TTL_MINUTES, settings=settings
    )
    connection: dict[str, Any] = {
        "transport": "streamable_http",
        "url": settings.agent_mcp_endpoint,
        "headers": {"Authorization": f"Bearer {token}"},
        "timeout": timedelta(seconds=settings.agent_mcp_timeout_seconds),
    }
    if http_client_factory is not None:
        connection["httpx_client_factory"] = http_client_factory
    client = MultiServerMCPClient({MCP_SERVER_KEY: connection})
    base_tools = await _get_tools(client)
    by_name = {tool.name: tool for tool in base_tools}
    missing = [name for name in TOOL_NAMES if name not in by_name]
    if missing:
        raise RuntimeError(f"the MCP server did not publish these tools: {missing}")
    return [_wrap_mcp(name, by_name[name]) for name in TOOL_NAMES]


async def _get_tools(client: Any) -> list[BaseTool]:
    """Read the tool list, awaiting the adapter whether or not it is a coroutine."""
    result = client.get_tools()
    if hasattr(result, "__await__"):
        return await result
    return list(result)


def _wrap_mcp(name: str, base: BaseTool) -> BaseTool:
    """One tool, delegating to the adapter's tool and shaping the same events."""
    spec = SPECS[name]

    async def _call(config: RunnableConfig = None, **kwargs: Any) -> str:
        turn = turn_of(config)
        call_id = _call_id()
        started = time.perf_counter()
        blocked = _blocked_order(name, config)
        if blocked is not None:
            _emit_start(turn, name, call_id, kwargs)
            return _emit(turn, name, call_id, kwargs, blocked, started=started)

        async def attempt(arguments: dict[str, Any]) -> dict[str, Any]:
            return _payload_from_mcp(await base.ainvoke(arguments))

        kwargs = await _seed_suggestion_query(
            name=name, arguments=kwargs, turn=turn, call=attempt
        )
        _emit_start(turn, name, call_id, kwargs)
        try:
            payload = await attempt(kwargs)
        except Exception as exc:  # noqa: BLE001 - a transport failure is a tool error
            return _emit_failure(turn, name, call_id, kwargs, started, exc)
        return _emit(turn, name, call_id, kwargs, payload, started=started)

    return StructuredTool(
        name=name,
        description=spec.description,
        args_schema=base.args_schema,
        coroutine=_call,
        response_format="content",
    )


def _payload_from_mcp(raw: Any) -> dict[str, Any]:
    """Turn an adapter result into the typed payload the in-process path returns.

    Why three shapes: the adapter answers content and artifact together, a transport
    hiccup can leave a text block list, and the structured content is the only shape
    that carries the full typed result.
    """
    content: Any = raw
    artifact: Any = None
    if isinstance(raw, tuple) and len(raw) == 2:
        content, artifact = raw
    if isinstance(artifact, dict):
        structured = artifact.get("structured_content") or artifact.get("structuredContent")
        if isinstance(structured, dict):
            return structured
    if isinstance(content, BaseModel):
        return content.model_dump(mode="json")
    if isinstance(content, dict):
        return content
    if isinstance(content, list):
        text = "".join(
            str(block.get("text", "")) for block in content if isinstance(block, dict)
        )
        return _payload_from_text(text)
    return _payload_from_text(str(content))


def _payload_from_text(text: str) -> dict[str, Any]:
    """Read a tool's text answer as JSON, or report it as plain content."""
    stripped = (text or "").strip()
    if stripped.startswith("{"):
        try:
            parsed = json.loads(stripped)
        except ValueError:
            parsed = None
        if isinstance(parsed, dict):
            return parsed
    return {"ok": True, "content": stripped}


async def _seed_suggestion_query(
    *,
    name: str,
    arguments: dict[str, Any],
    turn: TurnCapture | None,
    call: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]],
) -> dict[str, Any]:
    """Add a time-of-day search term when a vague suggestion turn searched with nothing.

    Why this exists at all: the leaning used to live only in the prompt, and a live run
    showed the model ignoring it and searching with an empty query, so the behaviour was
    model dependent. Seeding the argument here makes it deterministic without touching the
    model's choice to search, the route, the prompt or the tool schema.

    Why the transport supplies ``call``: both bindings must behave identically, so the
    decision and the fallback loop live in this one function and each transport only hands
    over a way to run the tool. Nothing about safety changes: the seeded text is one search
    filter applied alongside the diet, allergen, price, distance and opening predicates,
    which keep running in the same statement, so a seeded search can only narrow what the
    guardrails already allow and can never widen it.

    Why a fallback loop with a cap: the catalogue matches one substring per call, so a bucket
    term that this city's dish names do not use would otherwise answer the turn with an empty
    menu. At most SUGGESTION_PROBE_LIMIT terms are probed, then the unseeded call is the last
    resort, which bounds one suggestion search at four tool executions instead of one and
    still leaves the answer at least as complete as it would have been without a seed.

    Why a probe failure returns the original arguments and not the seeded ones: the wrapper
    emits tool.start from whatever it is handed and only its own try block can emit the
    matching error tool.end. Returning a seeded argument that never ran would report a call
    that did not happen, so a failed probe restores the pre-change path, where the wrapper
    starts with the original arguments and turns the failure into a paired error end.
    """
    terms = tuple(turn.suggestion_terms if turn else ())[: timeofday.SUGGESTION_PROBE_LIMIT]
    if name != "search_restaurants" or not terms:
        return arguments
    if str(arguments.get("query") or "").strip():
        # The model or the customer named something specific: that intent wins.
        return arguments
    original_query = arguments.get("query")
    for term in terms:
        seeded = {**arguments, "query": term}
        try:
            payload = await call(seeded)
        except Exception:  # noqa: BLE001 - see the docstring: fail back to the model's call
            logger.warning(
                "chat.suggestion_seed_failed",
                extra={"tool": name, "seeded_query": term, "bucket_terms": list(terms)},
            )
            return arguments
        if payload.get("ok") is False:
            # A typed rejection is an answer, not something a second search should mask.
            return seeded
        if payload.get("dishes") or payload.get("restaurants"):
            logger.info(
                "chat.suggestion_seeded",
                extra={
                    "tool": name,
                    "original_query": original_query,
                    "seeded_query": term,
                    "bucket_terms": list(terms),
                },
            )
            return seeded
    logger.info(
        "chat.suggestion_seed_exhausted",
        extra={"tool": name, "original_query": original_query, "bucket_terms": list(terms)},
    )
    return arguments


def _blocked_order(name: str, config: RunnableConfig | None) -> dict[str, Any] | None:
    """Refuse a model initiated place_order; only the place node may call it.

    Why a typed refusal instead of hiding the tool: an assistant that talks itself into
    placing an order is exactly the failure the confirmation invariant exists to stop,
    so the refusal is explicit, visible in the trace, and explains the correct path.
    """
    if name != PLACE_ORDER:
        return None
    configurable = (config or {}).get("configurable") or {}
    if configurable.get("tool_source") == GRAPH_TOOL_SOURCE:
        return None
    return {
        "ok": False,
        "error": {
            "code": "confirmation_required",
            "message": (
                "place_order is called by the application only, after the customer "
                "confirms the preview. Call preview_order and let the customer decide."
            ),
            "alternatives": [],
        },
    }


def _call_id() -> str:
    """Mint the id that pairs tool.start with tool.end.

    Why here: a direct call from the preview or place node has no model tool call to
    borrow an id from, so the trace id is minted where the trace is written and the
    model's own call ids stay what the model sees.
    """
    return f"call_{uuid.uuid4().hex[:16]}"


def _emit_start(
    turn: TurnCapture | None, name: str, call_id: str, arguments: dict[str, Any]
) -> None:
    _write(
        {
            "kind": "tool.start",
            "data": {
                "tool_call_id": call_id,
                "name": name,
                "args": _sanitize(arguments),
                "started_at": _iso_now(),
            },
        }
    )


def _emit(
    turn: TurnCapture | None,
    name: str,
    call_id: str,
    arguments: dict[str, Any],
    payload: dict[str, Any],
    *,
    started: float,
) -> str:
    """Record the result, write tool.end, then cart.updated, and return the message."""
    duration_ms = int(max(0.0, (time.perf_counter() - started) * 1000))
    ok = payload.get("ok") is not False
    if turn is not None:
        turn.tool_calls += 1
        _absorb(turn, name, arguments, payload)
    data: dict[str, Any] = {
        "tool_call_id": call_id,
        "name": name,
        "status": "ok" if ok else "rejected",
        "duration_ms": duration_ms,
        "summary": _summarise(name, payload),
        "result_brief": _brief(payload),
    }
    if not ok:
        error = payload.get("error") or {}
        data["error_code"] = str(error.get("code") or "tool_error")
    _write({"kind": "tool.end", "data": data})
    # Why after tool.end: the contract fixes that a cart panel updates because of a
    # finished tool call, never before the caller knows the call succeeded. Why only the
    # mutating tools: a read that reported cause "add" would tell the panel something
    # changed when nothing did.
    if ok and turn is not None and name in CART_TOOLS and isinstance(payload.get("cart"), dict):
        _write(
            {
                "kind": "cart.updated",
                "data": {
                    "cart": payload["cart"],
                    "cause": _cart_cause(name, arguments),
                },
            }
        )
    return json.dumps(_model_view(name, payload), ensure_ascii=False, default=str)


def _model_view(name: str, payload: dict[str, Any]) -> dict[str, Any]:
    """The payload as the model reads it, with catalogue text fenced.

    Why fence here: the description and the names come from the dataset, which contains
    deliberate prompt injections. The prompt tells the model that text between the tags is
    data, so this is that claim made true at the one place the text enters the
    conversation. The trace events keep the raw text, because a human reviewer wants to
    see what the restaurant actually wrote.
    """
    if name not in FENCED_TOOLS:
        return payload
    view = dict(payload)
    if isinstance(view.get("description"), str):
        view["description"] = _fence_text(view["description"])
    restaurant = view.get("restaurant")
    if isinstance(restaurant, dict):
        view["restaurant"] = _fence_place(restaurant)
    if isinstance(view.get("restaurants"), list):
        view["restaurants"] = [
            _fence_place(entry) if isinstance(entry, dict) else entry
            for entry in view["restaurants"]
        ]
    if isinstance(view.get("dishes"), list):
        view["dishes"] = [
            _fence_dish(entry) if isinstance(entry, dict) else entry for entry in view["dishes"]
        ]
    return view


def _fence_text(value: str) -> str:
    """Fence one free text value, leaving an empty one alone."""
    return fence(value) if value.strip() else value


def _fence_place(entry: dict[str, Any]) -> dict[str, Any]:
    """Fence a restaurant's name and description inside a copy of its entry."""
    fenced = dict(entry)
    if isinstance(fenced.get("name"), str):
        fenced["name"] = _fence_text(fenced["name"])
    if isinstance(fenced.get("description"), str):
        fenced["description"] = _fence_text(fenced["description"])
    return fenced


def _fence_dish(entry: dict[str, Any]) -> dict[str, Any]:
    """Fence a dish name, which is dataset text too."""
    fenced = dict(entry)
    if isinstance(fenced.get("name"), str):
        fenced["name"] = _fence_text(fenced["name"])
    return fenced


def _emit_failure(
    turn: TurnCapture | None,
    name: str,
    call_id: str,
    arguments: dict[str, Any],
    started: float,
    exc: Exception,
) -> str:
    """Report an unexpected tool failure as a typed tool message, never as a crash."""
    logger.warning("agent.tool_failed", extra={"tool": name, "error": type(exc).__name__})
    payload = {
        "ok": False,
        "error": {
            "code": "tool_unavailable",
            "message": f"{name} could not be completed",
            "alternatives": [],
        },
    }
    duration_ms = int(max(0.0, (time.perf_counter() - started) * 1000))
    if turn is not None:
        turn.tool_calls += 1
        turn.rejections.append(
            {"tool": name, "code": payload["error"]["code"], "message": payload["error"]["message"]}
        )
    _write(
        {
            "kind": "tool.end",
            "data": {
                "tool_call_id": call_id,
                "name": name,
                "status": "error",
                "duration_ms": duration_ms,
                "summary": f"{name} failed",
                "error_code": payload["error"]["code"],
            },
        }
    )
    return json.dumps(payload, ensure_ascii=False, default=str)


def _absorb(
    turn: TurnCapture, name: str, arguments: dict[str, Any], payload: dict[str, Any]
) -> None:
    """Keep the facts the graph needs: cart mirror, edit target, mint, order."""
    if payload.get("ok") is False:
        error = payload.get("error") or {}
        turn.rejections.append(
            {
                "tool": name,
                "code": str(error.get("code") or "tool_error"),
                "message": str(error.get("message") or ""),
                "dish_id": error.get("dish_id"),
                "allergen": error.get("allergen"),
                "alternatives": list(error.get("alternatives") or []),
            }
        )
        return
    cart = payload.get("cart")
    if isinstance(cart, dict):
        turn.cart = cart
    if name == "add_to_cart":
        dish_id = arguments.get("dish_id")
        if arguments.get("set_quantity") == 0:
            if turn.last_added_dish_id == dish_id:
                turn.last_added_dish_id = None
        elif isinstance(dish_id, str):
            turn.last_added_dish_id = dish_id
    elif name in ("search_restaurants", "get_menu"):
        _capture_dishes(turn, payload)
    elif name == "preview_order":
        confirmation = _confirmation_payload(payload)
        if confirmation is not None:
            turn.pending_confirmation = confirmation
    elif name == PLACE_ORDER:
        order = _order_payload(payload)
        if order is not None:
            turn.order_placed = order


DISH_CARD_FIELDS = ("dish_id", "name", "restaurant_name", "price_inr", "veg_type", "spice_level")
MAX_SUGGESTED_DISHES = 8


def _capture_dishes(turn: TurnCapture, payload: dict[str, Any]) -> None:
    """Keep the card fields of each dish hit, deduplicated, capped per turn.

    Why here: both tool transports funnel their payload through _absorb, so the
    capture covers the in-process and the MCP path with one branch. Only the
    fields a suggestion card needs travel to the client.
    """
    dishes = payload.get("dishes")
    if not isinstance(dishes, list):
        return
    seen = {dish.get("dish_id") for dish in turn.suggested_dishes}
    for dish in dishes:
        if not isinstance(dish, dict):
            continue
        if dish.get("safe_for_me") is False:
            # A card carries an Add button; never offer a dish the guardrails blocked.
            continue
        dish_id = dish.get("dish_id")
        if not isinstance(dish_id, str) or dish_id in seen:
            continue
        seen.add(dish_id)
        turn.suggested_dishes.append({key: dish.get(key) for key in DISH_CARD_FIELDS})
        if len(turn.suggested_dishes) >= MAX_SUGGESTED_DISHES:
            return


def _confirmation_payload(payload: dict[str, Any]) -> dict[str, Any] | None:
    """Shape the preview result into the confirm.request payload the graph emits."""
    confirmation = payload.get("confirmation")
    if not isinstance(confirmation, dict):
        return None
    confirmation_id = payload.get("confirmation_id") or confirmation.get("confirmation_id")
    if not confirmation_id:
        return None
    over_2000 = bool(confirmation.get("over_2000", payload.get("over_2000", False)))
    return {
        "confirmation_id": str(confirmation_id),
        "items": confirmation.get("items") or [],
        "item_count": int(confirmation.get("item_count") or 0),
        "subtotal_inr": int(confirmation.get("subtotal_inr") or 0),
        "delivery_fee_inr": int(confirmation.get("delivery_fee_inr") or 0),
        "total_inr": int(confirmation.get("total_inr") or 0),
        "currency": str(confirmation.get("currency") or "INR"),
        "over_2000": over_2000,
        "requires_ack": over_2000,
        "expires_at": confirmation.get("expires_at") or payload.get("expires_at"),
        "restaurant_id": confirmation.get("restaurant_id"),
        "restaurant_name": confirmation.get("restaurant_name"),
        "warnings": confirmation.get("warnings") or [],
        "cart_hash": confirmation.get("cart_hash"),
        "budget_threshold_inr": int(confirmation.get("budget_threshold_inr") or 0),
    }


def _order_payload(payload: dict[str, Any]) -> dict[str, Any] | None:
    """Shape the place result into the order.placed payload."""
    order = payload.get("order")
    if not isinstance(order, dict) or not order.get("order_id"):
        return None
    schedule = order.get("schedule") if isinstance(order.get("schedule"), dict) else {}
    return {
        "order_id": str(order["order_id"]),
        "status": str(order.get("status") or "PLACED"),
        "total_inr": int(order.get("total_inr") or 0),
        "currency": str(order.get("currency") or "INR"),
        "eta_minutes": int(order.get("eta_minutes") or 0),
        "estimated_delivery_at": schedule.get("delivered_at") or order.get("promised_by"),
        "restaurant_name": order.get("restaurant_name"),
        # Null until the tracking stream exists in phase 8, per the frozen contract.
        "tracking_url": None,
    }


def _summarise(name: str, payload: dict[str, Any]) -> str:
    """One human line for the tool trace, built from the typed result only."""
    if payload.get("ok") is False:
        error = payload.get("error") or {}
        return clip(
            f"{error.get('code') or 'error'}: {error.get('message') or ''}", SUMMARY_LIMIT
        )
    if name == "search_restaurants":
        return clip(
            f"{len(payload.get('restaurants') or [])} restaurants, "
            f"{len(payload.get('dishes') or [])} dishes",
            SUMMARY_LIMIT,
        )
    if name == "get_menu":
        restaurant = payload.get("restaurant") or {}
        closed = " (closed, cannot order)" if payload.get("orderable") is False else ""
        return clip(
            f"menu for {restaurant.get('name') or 'restaurant'}, "
            f"{len(payload.get('dishes') or [])} dishes{closed}",
            SUMMARY_LIMIT,
        )
    if name == "add_to_cart":
        line = payload.get("line") or {}
        if payload.get("removed"):
            return clip(f"removed {line.get('name') or 'dish'}", SUMMARY_LIMIT)
        if line:
            return clip(
                f"{line.get('name')} x{line.get('quantity')}, "
                f"INR {line.get('line_total_inr')}",
                SUMMARY_LIMIT,
            )
        cart = payload.get("cart") or {}
        return clip(f"cart {cart.get('item_count', 0)} items", SUMMARY_LIMIT)
    if name == "view_cart":
        cart = payload.get("cart") or {}
        return clip(
            f"cart {cart.get('item_count', 0)} items, INR {cart.get('total_inr', 0)}",
            SUMMARY_LIMIT,
        )
    if name == "preview_order":
        confirmation = payload.get("confirmation") or {}
        over = ", above the INR 2000 threshold" if confirmation.get("over_2000") else ""
        return clip(
            f"total INR {confirmation.get('total_inr', 0)} for "
            f"{confirmation.get('item_count', 0)} items{over}",
            SUMMARY_LIMIT,
        )
    if name == PLACE_ORDER:
        order = payload.get("order") or {}
        return clip(
            f"order {order.get('status')} for INR {order.get('total_inr', 0)}", SUMMARY_LIMIT
        )
    if name == "track_order":
        order = payload.get("order") or {}
        return clip(
            f"{order.get('status')}, {order.get('eta_minutes_remaining', 0)} min remaining",
            SUMMARY_LIMIT,
        )
    if name == "cancel_order":
        order = payload.get("order") or {}
        return clip(f"order {order.get('status')}", SUMMARY_LIMIT)
    return clip(name, SUMMARY_LIMIT)


def _brief(payload: dict[str, Any]) -> str:
    """A short result excerpt for the trace; never the whole menu."""
    if payload.get("ok") is False:
        error = payload.get("error") or {}
        return clip(
            json.dumps(
                {
                    "code": error.get("code"),
                    "message": error.get("message"),
                    "alternatives": error.get("alternatives") or [],
                },
                ensure_ascii=False,
                default=str,
            ),
            BRIEF_LIMIT,
        )
    keep = {
        key: payload[key]
        for key in ("total_inr", "item_count", "confirmation_id", "is_empty", "orderable")
        if key in payload
    }
    if isinstance(payload.get("cart"), dict):
        keep["cart_total_inr"] = payload["cart"].get("total_inr")
        keep["cart_item_count"] = payload["cart"].get("item_count")
    if isinstance(payload.get("confirmation"), dict):
        keep["confirmation_total_inr"] = payload["confirmation"].get("total_inr")
        keep["over_2000"] = payload["confirmation"].get("over_2000")
    if isinstance(payload.get("order"), dict):
        keep["order_id"] = payload["order"].get("order_id")
        keep["status"] = payload["order"].get("status")
    return clip(json.dumps(keep, ensure_ascii=False, default=str), BRIEF_LIMIT)


def _cart_cause(name: str, arguments: dict[str, Any]) -> str:
    """Name what changed the cart, in the frozen cause vocabulary."""
    if name == PLACE_ORDER:
        return "placed"
    if name == "add_to_cart":
        set_quantity = arguments.get("set_quantity")
        if set_quantity == 0:
            return "remove"
        if set_quantity is not None:
            return "set_quantity"
        return "add"
    return "add"


def _sanitize(arguments: dict[str, Any]) -> dict[str, Any]:
    """Keep the arguments printable: drop nulls and bound every string."""
    clean: dict[str, Any] = {}
    for key, value in (arguments or {}).items():
        if value is None:
            continue
        clean[key] = clip(value, ARG_TEXT_LIMIT) if isinstance(value, str) else value
    return clean


def _write(event: dict[str, Any]) -> None:
    """Send one custom event to the stream, ignoring a run that has no stream.

    Why swallow: the same wrapper is used by unit tests and by the eval runner, where
    no client is listening, and a missing writer must never fail a tool call.
    """
    writer: Callable[[Any], None] | None
    try:
        writer = get_stream_writer()
    except Exception:  # noqa: BLE001 - outside a graph run there is nothing to write to
        return
    if writer is None:
        return
    try:
        writer(event)
    except Exception:  # noqa: BLE001 - a closed stream must not break the tool call
        return


def _iso_now() -> str:
    """Timestamp for the trace, from the application clock so tests can freeze it."""
    from app.core import clock

    return clock.now().isoformat()
