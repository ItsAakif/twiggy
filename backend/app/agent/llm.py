"""The only place in the agent that names a model provider.

Why one factory: the eval numbers, the prompts and the graph must be identical
whichever provider answers, so provider selection, the API key lookup and the
temperature live here and nowhere else. A deployment swaps provider with one
environment change.

Why a missing key does not fail at startup: the test suite and every import path
must work without a credential, and a process that refuses to boot because an
optional feature is unconfigured would take the contract critical MCP server down
with it. The failure is therefore deferred to the first live call, where the error
message names the exact environment variable to set.
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass
from typing import Any, Literal

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatResult
from langchain_core.runnables import Runnable
from pydantic import BaseModel

from app.core.config import Settings

Provider = Literal["gemini", "openrouter", "groq"]

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
# Gemini thinking budget: the router and the ordering turns are short structured
# decisions, so no extended reasoning is requested and the latency stays predictable.
GEMINI_THINKING_BUDGET = 0

KEY_SETTING: dict[str, str] = {
    "gemini": "gemini_api_key",
    "openrouter": "openrouter_api_key",
    "groq": "groq_api_key",
}
KEY_ENV_VAR: dict[str, str] = {
    "gemini": "GEMINI_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "groq": "GROQ_API_KEY",
}

_JSON_OBJECT = re.compile(r"\{.*\}", re.DOTALL)


class LlmConfigurationError(RuntimeError):
    """A live model call was attempted without the configuration it requires.

    Why a distinct class: the chat router turns this into a typed error event with a
    clear message instead of a 500, and the operator reading the log sees which
    environment variable is missing.
    """


def api_key(settings: Settings) -> str | None:
    """The key for the configured provider, or None when it is absent or blank."""
    secret = getattr(settings, KEY_SETTING[settings.llm_provider], None)
    value = secret.get_secret_value() if secret is not None else ""
    return value.strip() or None


def missing_key_message(settings: Settings) -> str:
    """The one sentence an operator needs, naming the variable and the model."""
    return (
        f"{KEY_ENV_VAR[settings.llm_provider]} is not configured, so the Genie agent "
        f"cannot call {settings.llm_provider} model {settings.llm_model}"
    )


class MissingKeyChatModel(BaseChatModel):
    """Stands in for a provider model until a key exists; every call explains why.

    Why a model rather than None: the graph, the tool binding and the SSE layer are
    all built the same way whether or not a key is present, so there is exactly one
    code path and the failure surfaces as a clear error at call time.
    """

    provider: str = ""
    model_name: str = ""
    env_var: str = ""

    @property
    def _llm_type(self) -> str:
        return "twiggy-unconfigured"

    def bind_tools(self, tools: Any, **kwargs: Any) -> Runnable[Any, BaseMessage]:
        """Tool binding is a no-op so building the graph never depends on a key."""
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        raise LlmConfigurationError(
            f"{self.env_var} is not configured, so {self.provider} model "
            f"{self.model_name} cannot be called"
        )

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        return self._generate(messages, stop=stop, run_manager=run_manager, **kwargs)


def build_chat_model(settings: Settings) -> BaseChatModel:
    """Build the configured provider's chat model, or the unconfigured stand-in.

    Imports are local on purpose: a deployment that uses one provider should not pay
    the import cost of the other two, and a missing optional package must not stop
    the service from starting.
    """
    key = api_key(settings)
    if key is None:
        return MissingKeyChatModel(
            provider=settings.llm_provider,
            model_name=settings.llm_model,
            env_var=KEY_ENV_VAR[settings.llm_provider],
        )
    if settings.llm_provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=settings.llm_model,
            temperature=settings.llm_temperature,
            google_api_key=key,
            thinking_budget=GEMINI_THINKING_BUDGET,
        )
    if settings.llm_provider == "openrouter":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=settings.llm_model,
            temperature=settings.llm_temperature,
            api_key=key,
            base_url=OPENROUTER_BASE_URL,
        )
    from langchain_groq import ChatGroq

    return ChatGroq(
        model=settings.llm_model,
        temperature=settings.llm_temperature,
        api_key=key,
    )


@dataclass(frozen=True)
class StructuredReply:
    """A structured answer, the calls that produced it, and how many failed.

    Why every attempt and a failure count: a rate limited or flaky provider must show up
    in the cost log as retries, not as one clean call. A failed attempt cannot report its
    tokens, so the count is what keeps an eval report honest about pressure on the limit.
    """

    parsed: BaseModel | None
    attempts: tuple[AIMessage, ...]
    failures: int = 0

    @property
    def raw(self) -> AIMessage:
        return self.attempts[-1] if self.attempts else AIMessage(content="")

    @property
    def retries(self) -> int:
        return self.failures


FALLBACK_ATTEMPTS = 3
FALLBACK_BACKOFF_SECONDS = 0.5


class LlmGateway:
    """The model behind one interface: chat binds, router decides, usage follows.

    Why a gateway: the graph needs three things from a model (bind tools, answer a
    schema, report its own tokens) and a test needs to substitute all three with one
    scripted object. Keeping that seam here means the graph never imports a provider
    and never inspects a response format.
    """

    def __init__(self, settings: Settings, model: BaseChatModel | None = None) -> None:
        self.settings = settings
        self._model = model if model is not None else build_chat_model(settings)

    @property
    def provider(self) -> str:
        return self.settings.llm_provider

    @property
    def model_name(self) -> str:
        return self.settings.llm_model

    @property
    def model(self) -> BaseChatModel:
        return self._model

    def bind_tools(self, tools: list[Any]) -> Runnable[Any, BaseMessage]:
        """Attach the tool schemas to the model for one turn."""
        return self._model.bind_tools(tools)

    async def structured_invoke(
        self, schema: type[BaseModel], messages: list[BaseMessage]
    ) -> StructuredReply:
        """Ask for one object of ``schema``, retrying a failing provider a bounded time.

        Why bounded retries instead of a silent second call: a provider rejecting a
        request (429 or a 5xx) is pressure on a quota, and hiding it would deepen the
        limit and understate the cost. Each attempt is counted, the delay grows
        exponentially, and an exhausted budget raises so the turn ends with an honest
        error event instead of a fabricated answer.

        Why the JSON fallback stays: a model that answers with a bare JSON object instead
        of a tool call is a formatting difference, not a failure, and parsing it costs
        nothing. It is a parse of the same call, never a second call.
        """
        attempts: list[AIMessage] = []
        failures = 0
        max_attempts = max(1, int(getattr(self.settings, "llm_max_attempts", FALLBACK_ATTEMPTS)))
        base_delay = max(
            0.0, float(getattr(self.settings, "llm_retry_base_seconds", FALLBACK_BACKOFF_SECONDS))
        )
        last_error: Exception | None = None
        for index in range(max_attempts):
            if index and base_delay:
                await asyncio.sleep(base_delay * (2 ** (index - 1)))
            try:
                structured = self._model.with_structured_output(schema, include_raw=True)
                output = await structured.ainvoke(messages)
            except LlmConfigurationError:
                # A missing key cannot be fixed by waiting, so it fails immediately.
                raise
            except Exception as exc:  # noqa: BLE001 - a provider failure is retried
                failures += 1
                last_error = exc
                continue
            raw = output.get("raw") if isinstance(output, dict) else output
            message = raw if isinstance(raw, AIMessage) else AIMessage(content=str(raw))
            attempts.append(message)
            parsed = output.get("parsed") if isinstance(output, dict) else None
            if not isinstance(parsed, schema):
                parsed = _parse_from_text(schema, message.content)
            return StructuredReply(parsed=parsed, attempts=tuple(attempts), failures=failures)
        raise last_error if last_error is not None else LlmConfigurationError(
            "the model did not answer"
        )


def _parse_from_text(schema: type[BaseModel], content: Any) -> BaseModel | None:
    """Read the first JSON object in a text answer and validate it, or give up.

    A refusal to parse is not an error: the caller falls back to a deterministic
    route, which is the safe direction (a clarify rather than an unauthorised act).
    """
    if not isinstance(content, str) or not content.strip():
        return None
    match = _JSON_OBJECT.search(content)
    if match is None:
        return None
    try:
        return schema.model_validate(json.loads(match.group(0)))
    except (ValueError, TypeError):
        return None


def model_finish_reason(message: AIMessage) -> str:
    """Map a provider finish reason onto the two values the stream contract allows.

    Why: a truncated answer has to be marked as such for the client, and every
    provider spells the truncation differently, so the mapping lives next to the
    provider knowledge instead of inside the stream loop.
    """
    metadata = message.response_metadata or {}
    raw = str(metadata.get("finish_reason") or metadata.get("stop_reason") or "").lower()
    if raw in {"length", "max_tokens", "max_output_tokens", "incomplete"}:
        return "length"
    if raw in {"content_filter", "safety", "blocked"}:
        return "aborted"
    return "stop"
