"""POST /api/chat/turns: the chat stream, mapped from one graph run.

Why this layer exists: the frontend consumes one frozen event contract, and the graph
produces three different kinds of output (model tokens, node results, custom events
written by the tool wrapper). This module is the single place that maps them onto the
contract, so neither side has to know the other's internal shape.

Decisions worth defending:

- The resume decision is deterministic. When a checkpoint has a parked confirmation, the
  next message is matched by a small phrase list: a bare yes, a bare no, or anything else
  as an edit. No model call decides an irreversible step.
- The run does not belong to the connection. Frames are produced by a task that keeps
  going if the client disconnects, so a turn always finishes server side and its frames are
  kept for replay. A retry with the same client_turn_id then replays that answer instead of
  running the graph again, which is what makes a retry free of duplicate effects (no second
  human message, no second cart mutation).
- One turn per session at a time: a retry that arrives while the run is still going gets
  409 turn_in_flight, and the same id is replayed once the run has finished.
- A session belongs to the caller who created it. The check runs before the in-flight
  check, so a stranger cannot tell a busy session from a missing one, and it fails closed:
  if ownership cannot be read, the request is refused rather than waved through.
- Errors before the stream opens are normal HTTP statuses with the canonical envelope;
  errors after it opens are an error event followed by run.end, because a stream that has
  already sent run.start cannot take back its status code.
- Order tracking (G3) is out of band and its placement is a rule, not an accident: a run's
  own frames still start with run.start and end with run.end, the catch up status frames are
  written between run.start and the run's first word (so a reconnecting client learns where
  its orders stand before it reads new text), and live change frames are written after
  run.end for as long as the configured watch window lasts. A status frame never appears in
  the middle of a run's frames, and the watch stops for an order the moment it is terminal.
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import json
import time
import uuid
from collections import OrderedDict
from collections.abc import AsyncIterator, Iterable
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.types import Command
from pydantic import BaseModel, ConfigDict, Field

from app.agent.graph import (
    CONSTRAINT_CODES,
    pending_interrupt,
    session_owner_tag,
    thread_config,
)
from app.agent.llm import LlmConfigurationError, model_finish_reason
from app.agent.order_watch import OrderWatch
from app.agent.state import FinishReason
from app.agent import text, timeofday
from app.agent.text import normalize_phrase
from app.agent.tools_binding import TurnCapture
from app.agent.usage import shape_usage
from app.core.errors import AppError
from app.core.logging import get_logger
from app.core.security import CurrentAccount

logger = get_logger(__name__)

router = APIRouter(prefix="/api/chat", tags=["chat"])

SSE_MEDIA_TYPE = "text/event-stream; charset=utf-8"
SSE_HEADERS = {
    "Content-Type": SSE_MEDIA_TYPE,
    "Cache-Control": "no-cache, no-transform",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}
RETRY_MILLISECONDS = 3000
PING_COMMENT = ": ping\n\n"
RETRY_FRAME = f"retry: {RETRY_MILLISECONDS}\n\n"
MESSAGE_ID_PREFIX = "msg_"
DEFAULT_SESSION_PREFIX = "sess_"
TURN_FAILED_MESSAGE = "the assistant could not finish this turn"
SESSION_MISSING_MESSAGE = "no chat session matches that id"
SESSION_UNREADABLE_MESSAGE = "the chat session store is not reachable right now"
MAX_MESSAGE_CHARS_HARD_CAP = 8000
# The nodes whose message text is written for the customer. Everything else in the graph
# (the router, the profile load, the tool loop, the confirmation gate) produces state, not
# conversation, so its text must never become a transcript frame. 'confirm' speaks only on
# the decline path, where its acknowledgment prose is the answer the customer asked for.
SPEAKING_NODES = frozenset({"agent", "clarify", "refuse", "place", "preview", "confirm"})

# A confirmation is only ever a bare yes or a bare no. Anything longer is treated as an
# edit, which re-previews the cart instead of spending the confirmation id: a misread
# edit costs one extra preview, a misread yes costs an unwanted order.
YES_PHRASES = frozenset(
    {
        "yes",
        "yeah",
        "yep",
        "yup",
        "ya",
        "yes please",
        "ok",
        "okay",
        "okey",
        "sure",
        "confirm",
        "confirmed",
        "place it",
        "place the order",
        "place my order",
        "go ahead",
        "go for it",
        "do it",
        "proceed",
        "order it",
        "haan",
        "correct",
        "right",
        "sounds good",
        "fine",
        "absolutely",
        "definitely",
        "please do",
        # Romanized Hindi confirmations. Only phrases that are agreement on their own are
        # here: a hesitation ("ha", "han"), a question ("haan?", which the matcher demotes
        # by its punctuation) and anything carrying a change ("do kar do") stay edits,
        # because a misread toward yes spends the confirmation.
        "haan bhai",
        "ji haan",
        "bilkul",
        "theek hai",
        "thik hai",
        "teek hai",
        "kar do",
        "kardo",
        "place kar do",
        "order kar do",
    }
)
NO_PHRASES = frozenset(
    {
        "no",
        "nope",
        "nah",
        "na",
        "no thanks",
        "no thank you",
        "not now",
        "cancel",
        "stop",
        "dont",
        "do not",
        "wait",
        "hold on",
        "never mind",
        "nevermind",
        "abort",
        "skip it",
        "not this time",
        # Romanized Hindi refusals. Declining is the safe direction: a misread no costs one
        # turn and places nothing, while a misread yes spends the confirmation.
        "nahi",
        "nahin",
        "nahi chahiye",
        "rehne do",
        "rehne de",
        # A refusal that also says "let it be": declining is the safe direction, because a
        # misread no costs one turn and places nothing, so these compounds are safe to add
        # even though a compound carrying a change would never be.
        "nahi rehne do",
        "nahi rehne de",
        "mat karo",
    }
)
# Phrases that read as a change to the order rather than an answer to it. They are listed
# only so the intent is documented and so a test can prove the three tables never overlap:
# the matcher already sends every unknown phrase to edit, which is where a change belongs.
EDIT_PHRASES = frozenset(
    {
        "do kar do",
        "ek aur",
        "ek aur add kar do",
        "pehle wala",
        "woh wala",
        "voh wala",
    }
)
# The normalizer itself, and the politeness list it drops, live in app.agent.text: the
# suggestion classifier reads the same message and must not disagree about what the words
# are. Dropping a trailing politeness is why "yes thank you" reads as "yes".
# A reply that ends in (or contains) a question mark is a question, not an answer. The
# fullwidth form is included because a phone keyboard often produces it.
QUESTION_MARKS = ("?", "？")


class ChatTurnRequest(BaseModel):
    """One customer message. Identity is never in the body, only in the bearer token."""

    model_config = ConfigDict(extra="forbid")

    session_id: str | None = Field(default=None, max_length=64)
    message: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS_HARD_CAP)
    client_turn_id: str | None = Field(default=None, max_length=128)


class TurnRegistry:
    """Bounded in process memory: which session is busy and which turns already ran.

    Why per process and not in the database: a replay only has to survive a client retry
    within the same instance, and one instance is the deployment shape. The checkpoint is
    the durable part; this is the cheap part. Keys carry the owner tag, so guessing
    another caller's ids replays nothing.
    """

    def __init__(self, *, capacity: int = 256) -> None:
        self.capacity = max(1, capacity)
        self._finished: OrderedDict[tuple[str, str, str], list[str]] = OrderedDict()
        self._in_flight: set[str] = set()
        self._tasks: set[asyncio.Task[Any]] = set()

    def stored(
        self, owner: str, session_id: str, client_turn_id: str | None
    ) -> list[str] | None:
        """The frames of a finished turn with this key, if it is still remembered."""
        if not client_turn_id:
            return None
        frames = self._finished.get((owner, session_id, client_turn_id))
        if frames is None:
            return None
        return list(frames)

    def store(
        self, owner: str, session_id: str, client_turn_id: str | None, frames: list[str]
    ) -> None:
        """Remember a finished turn, dropping the oldest entry beyond the bound."""
        if not client_turn_id:
            return
        key = (owner, session_id, client_turn_id)
        self._finished[key] = list(frames)
        self._finished.move_to_end(key)
        while len(self._finished) > self.capacity:
            self._finished.popitem(last=False)

    def begin(self, session_id: str) -> bool:
        """Claim the session for one turn; False when a turn is already running."""
        if session_id in self._in_flight:
            return False
        self._in_flight.add(session_id)
        return True

    def end(self, session_id: str) -> None:
        """Release the session."""
        self._in_flight.discard(session_id)

    def is_in_flight(self, session_id: str) -> bool:
        return session_id in self._in_flight

    def track(self, task: asyncio.Task[Any]) -> None:
        """Keep a strong reference so a detached run is not garbage collected."""
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def clear(self) -> None:
        """Forget everything; used by tests and by nothing else."""
        self._finished.clear()
        self._in_flight.clear()


def asks_a_question(text: str) -> bool:
    """Whether a reply carries a question mark, so it is a question and never an answer.

    Why this exists: normalize_phrase strips punctuation, which made "haan?" and "haan" the
    same string, so a customer checking something ("haan?" meaning "really?") would have
    spent a confirmation. The punctuation is the only signal a scripted matcher has for
    that, and the safe direction is edit: an edit re-previews and never places, so the
    customer can answer again with a bare yes.
    """
    return any(mark in str(text or "") for mark in QUESTION_MARKS)


def match_decision(text: str) -> dict[str, str]:
    """Map the customer's reply to yes, no or edit, deterministically.

    Why not a model: the decision spends an irreversible capability, so it must be the
    same every time and explainable in one sentence: only a bare yes confirms and only a
    bare no declines; every other sentence is an edit request. A hesitation such as "ha"
    is deliberately not a yes, because a misread in that direction spends the confirmation,
    and anything phrased as a question falls to edit for the same reason.
    """
    if asks_a_question(text):
        return {"decision": "edit", "text": text}
    phrase = normalize_phrase(text or "")
    if phrase in YES_PHRASES:
        return {"decision": "yes", "text": text}
    if phrase in NO_PHRASES:
        return {"decision": "no", "text": text}
    return {"decision": "edit", "text": text}


def registry_for(request: Request) -> TurnRegistry:
    """The per app registry, created once on first use."""
    registry = getattr(request.app.state, "chat_registry", None)
    if isinstance(registry, TurnRegistry):
        return registry
    capacity = int(getattr(request.app.state.settings, "chat_turn_cache_size", 256) or 256)
    registry = TurnRegistry(capacity=capacity)
    request.app.state.chat_registry = registry
    return registry


@router.post("/turns")
async def create_turn(
    payload: ChatTurnRequest,
    request: Request,
    account: CurrentAccount,
) -> StreamingResponse:
    """Run one turn for the caller and stream it as server sent events."""
    settings = request.app.state.settings
    graph = getattr(request.app.state, "agent_graph", None)
    if graph is None:
        raise AppError(
            "chat_unavailable",
            "the assistant is not available on this instance",
        )
    limit = int(getattr(settings, "chat_max_message_chars", MAX_MESSAGE_CHARS_HARD_CAP))
    if len(payload.message) > limit:
        raise AppError(
            "validation_error",
            f"a message may be at most {limit} characters",
            details={"field": "message", "limit": limit},
        )
    registry = registry_for(request)
    session_id = (payload.session_id or "").strip() or f"{DEFAULT_SESSION_PREFIX}{uuid.uuid4().hex}"
    client_turn_id = (payload.client_turn_id or "").strip() or None
    owner = session_owner_tag(account, session_id, settings)
    replayed = registry.stored(owner, session_id, client_turn_id)
    if replayed is not None:
        return _response(_replay(replayed))
    # Why the ownership check comes before the in-flight check: otherwise a stranger could
    # tell a busy session (409) from an idle one (404) and so map other callers' sessions.
    await _assert_session_owner(graph, session_id, owner)
    if not registry.begin(session_id):
        raise AppError(
            "turn_in_flight",
            "a turn is already running for this session; retry with the same client_turn_id",
            details={"session_id": session_id},
        )
    try:
        start = await _start_payload(graph, session_id, payload.message)
    except Exception:
        registry.end(session_id)
        raise
    # One time context per turn, captured here and reused by both prompt builders and by the
    # seeded search terms to find. Why once: a turn can run across a bucket boundary, and a
    # prompt that says evening while the search seeds lunch would be a lie either way.
    time_context = timeofday.time_of_day(account.city)
    turn = TurnCapture(
        account=account,
        session_id=session_id,
        turn_id=str(uuid.uuid4()),
        settings=settings,
        # Why only on a new turn: a resume answers a parked confirmation, so its message is
        # a yes, a no or an edit and never a request for a suggestion. Computing the terms
        # from the message that starts a turn keeps the seed out of the confirmation path
        # entirely, which is the one path that must stay untouched.
        suggestion_terms=(
            ()
            if start["resumed"]
            else timeofday.suggestion_terms_for(payload.message, time_context)
        ),
        time_context=time_context,
    )
    stream = TurnStream(
        graph=graph,
        turn=turn,
        start=start,
        settings=settings,
        registry=registry,
        client_turn_id=client_turn_id,
        owner=owner,
    )
    return _response(stream.consume())


def _response(stream: AsyncIterator[str] | Iterable[str]) -> StreamingResponse:
    """One place that fixes the response headers the contract requires."""
    return StreamingResponse(stream, headers=dict(SSE_HEADERS), media_type=SSE_MEDIA_TYPE)


async def _replay(frames: list[str]) -> AsyncIterator[str]:
    """Re-send a finished turn exactly as it was streamed the first time."""
    for frame in frames:
        yield frame


async def _assert_session_owner(graph: Any, session_id: str, owner: str) -> None:
    """Refuse to touch a session another caller created, and fail closed if unsure.

    Why 404 and not 403: the answer must not confirm that someone else's session exists,
    which is the same anti enumeration rule the confirmation ids follow. Why a read failure
    is 503 rather than a pass: the check is the only thing standing between a guessed
    session id and another caller's thread, so "could not check" must never mean "allowed".
    """
    try:
        snapshot = await graph.aget_state(thread_config(session_id))
    except Exception:  # noqa: BLE001 - the store is unavailable, so refuse the turn
        logger.warning("chat.session_unreadable", extra={"session_id": session_id})
        raise AppError("chat_unavailable", SESSION_UNREADABLE_MESSAGE) from None
    recorded = (getattr(snapshot, "values", {}) or {}).get("session_owner")
    if recorded and not hmac.compare_digest(str(recorded), owner):
        raise AppError("session_not_found", SESSION_MISSING_MESSAGE)


async def _start_payload(graph: Any, session_id: str, message: str) -> dict[str, Any]:
    """Decide whether this message resumes a parked confirmation or starts a turn."""
    parked = await pending_interrupt(graph, session_id)
    if parked is None:
        return {
            "resumed": False,
            "input": {"messages": [HumanMessage(content=message)]},
        }
    return {"resumed": True, "input": Command(resume=match_decision(message))}


class TurnStream:
    """One graph run, produced independently of the client's read loop.

    Why a producer task rather than a loop inside the response generator: a dropped
    connection must not abandon work that has already been committed. The run finishes,
    its frames are stored under the caller's turn key, and a retry replays them, so the
    graph never runs twice for one customer message.
    """

    def __init__(
        self,
        *,
        graph: Any,
        turn: TurnCapture,
        start: dict[str, Any],
        settings: Any,
        registry: TurnRegistry,
        client_turn_id: str | None,
        owner: str,
    ) -> None:
        self.graph = graph
        self.turn = turn
        self.start = start
        self.settings = settings
        self.registry = registry
        self.client_turn_id = client_turn_id
        self.owner = owner
        self.frames: list[str] = []
        self.queue: asyncio.Queue[str | None] = asyncio.Queue()
        self.seq = 0
        self.message_id: str | None = None
        self.delta_message_id: str | None = None
        self.delta_seq = 0
        self.tool_calls_seen = 0
        self.run_usage: dict[str, float] = {
            "input_tokens": 0,
            "output_tokens": 0,
            "cost_usd": 0.0,
        }
        self.failed = False
        self.paused = False
        self.started = time.perf_counter()
        self.ping_seconds = max(0.001, float(getattr(settings, "chat_ping_seconds", 15.0) or 15.0))
        # Live order tracking (brief G3). The watcher reads only this caller's orders and
        # writes only order.status frames, so it cannot reach the transcript or the graph.
        self.watch = OrderWatch(account=turn.account, settings=settings)
        self.task: asyncio.Task[Any] | None = None

    async def consume(self) -> AsyncIterator[str]:
        """Yield what the producer writes, and keep the producer alive if we stop early."""
        # Why the registry holds the task: a client that disconnects closes this generator,
        # and the run must stay referenced and keep going rather than being collected.
        self.task = asyncio.create_task(self.produce())
        self.registry.track(self.task)
        try:
            while True:
                frame = await self.queue.get()
                if frame is None:
                    return
                yield frame
        finally:
            # Nothing is cancelled here on purpose: the run has effects and an answer.
            if self.task is not None and not self.task.done():
                logger.info("chat.client_detached", extra={"session_id": self.turn.session_id})

    # --- frame writing ---------------------------------------------------------

    def _push_raw(self, frame: str) -> None:
        self.frames.append(frame)
        self.queue.put_nowait(frame)

    def _emit(self, event: str, data: dict[str, Any]) -> None:
        self.seq += 1
        self._push_raw(
            f"id: {self.seq}\nevent: {event}\n"
            f"data: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"
        )

    # --- live order tracking (G3) -------------------------------------------------

    async def _watch_catch_up(self) -> None:
        """Tell a reconnecting client where its orders already stand.

        Why a fresh read rather than stored history: the status is a function of the schedule
        and the clock, so the only honest catch up is the one resolved now.
        """
        await self._watch_poll()

    async def _watch_poll(self) -> None:
        """Resolve every watched order and write a frame for each status that changed."""
        try:
            frames = await self.watch.poll()
        except Exception as exc:  # noqa: BLE001 - tracking must never break the turn
            # Why swallow: the answer the customer asked for has already been produced, and a
            # failed status read is not an error in it. The turn log records it, the stream
            # continues, and the next tick tries again.
            logger.warning(
                "chat.watch_failed",
                extra={"error": type(exc).__name__, "session_id": self.turn.session_id},
            )
            return
        for frame in frames:
            self._emit("order.status", frame.payload())

    async def _watch_window(self) -> None:
        """Keep the stream open after run.end and push status changes until the window ends.

        Why bounded: a stream that never closes holds a socket and a worker, so the window is
        configured, and it also closes as soon as nothing is left in flight. Why a ping on a
        quiet tick: the client and every proxy in between must see the connection is alive
        even when no order moved.
        """
        if not self.watch.enabled:
            return
        deadline = time.monotonic() + self.watch.window_seconds
        while self.watch.active:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return
            await asyncio.sleep(min(self.watch.tick_seconds, remaining))
            before = self.seq
            await self._watch_poll()
            if self.seq == before:
                self._push_raw(PING_COMMENT)

    # --- production ------------------------------------------------------------

    async def produce(self) -> None:
        """Run the graph, write the event sequence, and remember it when the run ends."""
        try:
            self._push_raw(RETRY_FRAME)
            # Why an immediate ping: the client learns the connection is live before the
            # first token, and a proxy buffering until the first byte cannot hold it back.
            self._push_raw(PING_COMMENT)
            self._emit(
                "run.start",
                {
                    "run_id": self.turn.turn_id,
                    "turn_id": self.turn.turn_id,
                    "session_id": self.turn.session_id,
                    "resumed": bool(self.start["resumed"]),
                    "ts": _iso_now(),
                },
            )
            # Why catch up here and not later: a client that reconnects must learn where its
            # orders stand before any new text arrives, and reading the orders now keeps the
            # read off the run's own database window, so a poll can never share a connection
            # with a tool call the run is making.
            await self._watch_catch_up()
            try:
                await self._drive()
                await self._finish()
            except Exception as exc:  # noqa: BLE001 - every failure becomes an event
                self.failed = True
                logger.warning(
                    "chat.turn_failed",
                    extra={"error": type(exc).__name__, "session_id": self.turn.session_id},
                )
                self._emit("error", _error_payload(exc))
                with contextlib.suppress(Exception):
                    await self._finish()
            finally:
                # Why always: the frames are the turn's answer whether the client stayed or
                # not, and a retry with the same client_turn_id must get that answer instead
                # of a second run that would append the message and mutate the cart again.
                # Why before the watch window: the turn is complete and replayable here, so a
                # retry is answered at once instead of waiting for tracking to finish.
                self.registry.store(
                    self.owner, self.turn.session_id, self.client_turn_id, self.frames
                )
            # Why after run.end: the frozen invariant is that a run's own frames start with
            # run.start and end with run.end. Status frames are out of band, so they never
            # sit between the run's frames and they never renumber them.
            await self._watch_window()
        finally:
            # Why guarded here and not in the inner block: whatever fails, the session must be
            # released, or every later turn for it would answer 409 for the life of the
            # process. Releasing twice is a no-op, so the inner paths stay free to release
            # early when the turn is done.
            self.registry.end(self.turn.session_id)
            self.queue.put_nowait(None)

    async def _drive(self) -> None:
        """Consume the graph's three stream modes, pinging while it is quiet."""
        events: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()

        async def pump() -> None:
            try:
                async for mode, chunk in self.graph.astream(
                    self.start["input"],
                    thread_config(self.turn.session_id, self.turn),
                    stream_mode=["messages", "updates", "custom"],
                ):
                    await events.put(("chunk", (mode, chunk)))
            except BaseException as exc:  # noqa: BLE001 - reported as an error event
                await events.put(("error", exc))
            finally:
                await events.put(("done", None))

        pump_task = asyncio.create_task(pump())
        try:
            while True:
                try:
                    kind, value = await asyncio.wait_for(events.get(), timeout=self.ping_seconds)
                except asyncio.TimeoutError:
                    self._push_raw(PING_COMMENT)
                    continue
                if kind == "done":
                    return
                if kind == "error":
                    raise value if isinstance(value, BaseException) else RuntimeError(kind)
                mode, chunk = value
                self._handle(mode, chunk)
        finally:
            pump_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await pump_task

    def _handle(self, mode: str, chunk: Any) -> None:
        """Map one streamed item onto frames."""
        if mode == "messages":
            text = streamed_delta(chunk)
            if not text:
                return
            if self.delta_message_id is None:
                self.delta_message_id = f"{MESSAGE_ID_PREFIX}{uuid.uuid4().hex[:12]}"
                self.delta_seq = 0
            self.delta_seq += 1
            self._emit(
                "message.delta",
                {"message_id": self.delta_message_id, "seq": self.delta_seq, "delta": text},
            )
            return
        if mode == "updates":
            for key, update in (chunk or {}).items():
                if key == "__interrupt__":
                    self.paused = True
                    continue
                if not isinstance(update, dict):
                    continue
                self._handle_update(key, update)
            return
        kind = str((chunk or {}).get("kind") or "")
        data = (chunk or {}).get("data")
        if not kind or not isinstance(data, dict):
            return
        if kind == "usage":
            self._absorb_usage(data)
        elif kind == "tool.start":
            self.tool_calls_seen += 1
        self._emit(kind, data)

    def _handle_update(self, node: str, update: dict[str, Any]) -> None:
        """Map one node update: its usage events and any assistant text it produced."""
        for usage in update.get("usage_events") or []:
            if isinstance(usage, dict) and usage:
                self._absorb_usage(usage)
                self._emit("usage", usage)
        for message in update.get("messages") or []:
            if node not in SPEAKING_NODES:
                # Why skip instead of filtering by type only: a node that does not speak
                # has nothing to say to the customer, and shipping its text would put
                # internal output on screen. Silence is the safe default for a new node.
                continue
            if not isinstance(message, AIMessage):
                continue
            content = _streamed_text(message)
            if not content.strip():
                continue
            finish = model_finish_reason(message)
            # Why no delta here: deltas come from the message stream alone. A live run
            # showed the same node-authored text arriving twice, once as a delta nobody
            # closed (a bubble stuck pending in the client) and once closed here, because
            # the message stream carries node-appended messages too. One writer per text
            # means one bubble, and an id that is always closed.
            identity = self.delta_message_id or f"{MESSAGE_ID_PREFIX}{uuid.uuid4().hex[:12]}"
            payload: dict[str, Any] = {
                "message_id": identity,
                "content": content,
                "finish_reason": finish,
            }
            # Additive contract field: suggestion cards for the answer, captured
            # from this turn's catalogue searches. Only the agent node speaks
            # suggestions; preview/confirm bubbles must not grow dish cards.
            if node == "agent" and self.turn.suggested_dishes:
                payload["dishes"] = self.turn.suggested_dishes[:6]
                # Each dish rides at most one bubble; later messages in the same
                # turn would otherwise repeat the same cards.
                self.turn.suggested_dishes.clear()
            self._emit("message.end", payload)
            self.message_id = identity
            self.delta_message_id = None

    def _absorb_usage(self, usage: dict[str, Any]) -> None:
        """Add one call's tokens and cost to this run, never to the whole thread.

        Why per run: a resumed turn does not re-run the profile load, so the checkpoint
        still holds the previous turn's totals. Reporting those would double count cost.
        """
        for key in ("input_tokens", "output_tokens"):
            value = usage.get(key)
            if isinstance(value, (int, float)):
                self.run_usage[key] = self.run_usage.get(key, 0) + value
        cost = usage.get("cost_usd")
        if isinstance(cost, (int, float)):
            self.run_usage["cost_usd"] = self.run_usage.get("cost_usd", 0.0) + float(cost)

    async def _finish(self) -> None:
        """Read the final state and close the run with its summary."""
        values = await _final_values(self.graph, self.turn.session_id)
        if not self.paused:
            self.paused = bool(await pending_interrupt(self.graph, self.turn.session_id))
        finish = _finish_reason(values, paused=self.paused, failed=self.failed)
        if self.message_id is None:
            self.message_id = _last_assistant_id(values)
        usage = shape_usage(
            {
                "input_tokens": self.run_usage.get("input_tokens", 0),
                "output_tokens": self.run_usage.get("output_tokens", 0),
                "cost_usd": self.run_usage.get("cost_usd", 0.0),
            },
            model=str((values.get("usage") or {}).get("model") or self.settings.llm_model),
            provider=str(
                (values.get("usage") or {}).get("provider") or self.settings.llm_provider
            ),
        )
        self._emit(
            "run.end",
            {
                "run_id": self.turn.turn_id,
                "turn_id": self.turn.turn_id,
                "finish_reason": finish,
                "message_id": self.message_id,
                "usage": usage,
                "tool_call_count": self.tool_calls_seen,
                "latency_ms": int(max(0.0, (time.perf_counter() - self.started) * 1000)),
            },
        )


def streamed_delta(chunk: Any) -> str:
    """The customer visible text of one streamed item, or an empty string.

    Why both the node and the message type have to agree: stream_mode "messages" carries
    every chat model call in the graph, which is the agent's own answer, the router's
    structured output, and (through langchain's function calling loop) the raw tool result
    as a ToolMessage. A live run with a real streaming model showed all three reaching the
    transcript as message.delta frames, and the committed frontend appends every delta
    verbatim, so a customer would read internal JSON. Only an AI message from a speaking
    node is text the customer asked for. AIMessage covers both shapes the stream produces:
    a chunk while a provider streams, and the whole message when it does not.
    """
    if not isinstance(chunk, (tuple, list)) or len(chunk) < 2:
        return ""
    message, metadata = chunk[0], chunk[1]
    if not isinstance(metadata, dict):
        return ""
    if metadata.get("langgraph_node") not in SPEAKING_NODES:
        return ""
    if not isinstance(message, AIMessage):
        # A ToolMessage is the tool result langchain's function calling loop feeds back
        # into the model, never something a customer reads.
        return ""
    return _streamed_text(message)


def _streamed_text(message: Any) -> str:
    """The customer visible text of one message, or an empty string.

    Why the blocks are unpacked instead of stringified: a real provider answers with a list
    of content blocks, and str() on that list produces a Python repr with single quotes and
    whatever the provider attached to the block. A live run put exactly that repr, including
    the model's internal thought signature, into message.end, and the committed client
    overwrites the transcript with that content. Both the delta and the end therefore read
    text through this one function, so the two frames always agree by construction.
    """
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(_block_text(block) for block in content)
    return ""


def _block_text(block: Any) -> str:
    """The text of one content block, or an empty string for anything else.

    Why the type check: reasoning blocks and tool-call blocks sit beside the visible text,
    and neither is something a customer reads. A block without a type is text, which is the
    shape a provider-neutral message uses.
    """
    if isinstance(block, str):
        return block
    if not isinstance(block, dict):
        return ""
    if str(block.get("type") or "text").lower() != "text":
        return ""
    text = block.get("text")
    return text if isinstance(text, str) else ""


async def _final_values(graph: Any, session_id: str) -> dict[str, Any]:
    """The checkpointed state after the run, or an empty mapping if it cannot be read."""
    try:
        snapshot = await graph.aget_state(thread_config(session_id))
    except Exception:  # noqa: BLE001 - the turn already streamed; report what we have
        logger.warning("chat.state_unavailable", extra={"session_id": session_id})
        return {}
    return dict(getattr(snapshot, "values", {}) or {})


def _last_assistant_id(values: dict[str, Any]) -> str | None:
    """The id of the last assistant message, for the run.end summary."""
    for message in reversed(values.get("messages") or []):
        if isinstance(message, AIMessage) and getattr(message, "id", None):
            return str(message.id)
    return None


def _finish_reason(values: dict[str, Any], *, paused: bool, failed: bool) -> str:
    """The one word the client shows for how the turn ended."""
    if failed:
        return "error"
    if paused:
        return "awaiting_confirmation"
    explicit = values.get("finish_reason")
    allowed: tuple[FinishReason, ...] = (
        "answered",
        "clarify",
        "refused",
        "awaiting_confirmation",
        "order_placed",
        "max_turns",
        "error",
    )
    if explicit in allowed and explicit != "error":
        return str(explicit)
    if values.get("order_placed"):
        return "order_placed"
    errors = values.get("errors") or []
    if any(str(error.get("code")) in CONSTRAINT_CODES for error in errors if isinstance(error, dict)):
        return "refused"
    return "answered"


def _error_payload(exc: BaseException) -> dict[str, Any]:
    """A safe error event: a known code keeps its meaning, anything else stays generic."""
    if isinstance(exc, LlmConfigurationError):
        return {"code": "llm_unavailable", "message": str(exc), "retryable": True}
    if isinstance(exc, AppError):
        retryable = exc.code in {"chat_unavailable", "turn_failed"}
        return {"code": exc.code, "message": exc.message, "retryable": retryable}
    return {"code": "turn_failed", "message": TURN_FAILED_MESSAGE, "retryable": True}


def _iso_now() -> str:
    """Timestamp from the application clock, so a frozen clock is honoured in tests."""
    from app.core import clock

    return clock.now().isoformat()
