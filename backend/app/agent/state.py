"""The state one Genie turn carries, plus the router's answer shape.

Why a TypedDict rather than a model: LangGraph checkpoints this per session and
message history grows through the add_messages reducer, so the container has to be
cheap to merge. Everything crossing a boundary that a client can see is still a
Pydantic model, in app.commerce.schemas and app.mcp_server.schemas.

Why the route is a separate decision object: "act, ask, or refuse" is the question
the whole turn depends on, so it is one structured answer the code can inspect,
validate and override, never a sentence the rest of the graph has to parse.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

RouteAction = Literal["act", "clarify", "refuse"]
ConfirmationDecision = Literal["yes", "no", "edit"]
FinishReason = Literal[
    "answered",
    "clarify",
    "refused",
    "awaiting_confirmation",
    "order_placed",
    "max_turns",
    "error",
]

CLARIFY_MIN_OPTIONS = 2
CLARIFY_MAX_OPTIONS = 4
REASON_MAX_CHARS = 200
DEFAULT_ROUTE = "act"


class ProfileSnapshot(BaseModel):
    """What the assistant may believe about the caller, all of it read server side.

    Why a snapshot and not the Account: the Account carries the user id and the
    token derived identity, and nothing that reaches a prompt or the checkpoint may
    carry an identity field. This is the safe projection, one per turn.
    """

    model_config = ConfigDict(extra="forbid")

    diet: str = "nonveg"
    allergens: list[str] = Field(default_factory=list)
    city: str = ""
    address_line: str = ""
    default_budget_inr: int | None = None
    display_name: str | None = None


class RouteDecision(BaseModel):
    """The router's single structured answer for one user message.

    ``reason`` exists for the log and the walkthrough, never for the user: it is the
    one line answer to "why did the agent act rather than ask".
    """

    model_config = ConfigDict(extra="forbid")

    action: RouteAction = DEFAULT_ROUTE
    reason: str = ""
    question: str | None = None
    options: list[str] = Field(default_factory=list)
    refusal_reason: str | None = None

    @field_validator("reason")
    @classmethod
    def _clip_reason(cls, value: str) -> str:
        """Truncate rather than reject: a long reason must not sink a valid route."""
        return (value or "").strip()[:REASON_MAX_CHARS]

    @model_validator(mode="after")
    def _require_shape(self) -> RouteDecision:
        """A clarify needs a question and two to four choices; a refuse needs a cause.

        Why enforce here: the clarify and refuse nodes render exactly these fields, so
        an incomplete decision is caught while the router can still be corrected by
        the deterministic backstop instead of producing an empty card in the UI.
        """
        if self.action == "clarify":
            if not (self.question or "").strip():
                raise ValueError("a clarify decision needs a question")
            options = [option.strip() for option in self.options if option.strip()]
            if not CLARIFY_MIN_OPTIONS <= len(options) <= CLARIFY_MAX_OPTIONS:
                raise ValueError(
                    f"a clarify decision needs {CLARIFY_MIN_OPTIONS} to "
                    f"{CLARIFY_MAX_OPTIONS} options"
                )
            self.options = options
        if self.action == "refuse" and not (self.refusal_reason or "").strip():
            raise ValueError("a refuse decision needs a refusal_reason")
        return self

    def as_state(self) -> dict[str, Any]:
        """The plain dict the checkpoint stores, so a resumed turn needs no schema."""
        return self.model_dump()


class GenieState(TypedDict, total=False):
    """One conversation thread, checkpointed under the session id.

    Turn scoped fields (route, counters, usage, decisions) are reset by load_profile
    at the start of every new turn; session scoped fields (messages) accumulate.
    """

    messages: Annotated[list[BaseMessage], add_messages]
    session_id: str
    turn_id: str
    session_owner: str
    user_profile: dict[str, Any] | None
    order_history: list[dict[str, Any]]
    route: dict[str, Any] | None
    clarify_asked_this_turn: bool
    cart: dict[str, Any] | None
    pending_confirmation: dict[str, Any] | None
    last_added_dish_id: str | None
    order_placed: dict[str, Any] | None
    confirmation_decision: str | None
    tool_calls: int
    model_calls: int
    usage: dict[str, Any]
    usage_log: list[dict[str, Any]]
    usage_events: list[dict[str, Any]]
    errors: list[dict[str, Any]]
    finish_reason: str | None


def clarify_options(question_id: str, options: list[str]) -> list[dict[str, str]]:
    """Shape router options into the clarify event's frozen {id,label,value} list.

    Why the id: the frontend keeps one clarify card per question, and a stable id per
    option lets a click post the value back without the client inventing one.
    """
    return [
        {
            "id": f"{question_id}-{index + 1}",
            "label": option,
            "value": option,
        }
        for index, option in enumerate(options)
    ]
