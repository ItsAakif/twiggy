"""Per call token and cost accounting for the agent.

Why this module exists: the eval report has to state a real cost per intent, and a
cost that is quietly zero because a model name was not in the price table would be
a false number. So the price of the configured model is resolved up front, one
record is produced per model call with the node that spent it, and the turn total is
the sum of those records.

Token counts are read from the message the provider returned, never estimated from
characters: an estimate would be an invented number in a published report.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from langchain_core.messages import BaseMessage

from app.agent.llm import LlmConfigurationError
from app.core.config import MODEL_PRICE_PER_MTOK

TOKENS_PER_MTOK = 1_000_000
COST_DECIMALS = 8


@dataclass(frozen=True)
class ModelPrice:
    """Rupee free price pair for one provider model, per million tokens."""

    provider: str
    model: str
    input_per_mtok: float
    output_per_mtok: float


def price_for(provider: str, model: str) -> ModelPrice:
    """The configured price, or a hard failure naming what to add.

    Why fail here: an unknown model would otherwise be reported at 0.00 USD, which
    is exactly the kind of invented eval number the project forbids.
    """
    prices = MODEL_PRICE_PER_MTOK.get(provider, {})
    pair = prices.get(model)
    if pair is None:
        raise LlmConfigurationError(
            f"no price configured for provider {provider!r} model {model!r}; add it to "
            "MODEL_PRICE_PER_MTOK in app/core/config.py with its source and date before "
            "running a costed evaluation"
        )
    return ModelPrice(
        provider=provider, model=model, input_per_mtok=pair[0], output_per_mtok=pair[1]
    )


def empty_usage(model: str = "", provider: str = "") -> dict[str, Any]:
    """The all required run.end shape, zeroed, so no consumer sees a missing key."""
    return {
        "input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
        "cost_usd": 0.0,
        "model": model,
        "provider": provider,
    }


def read_tokens(message: BaseMessage) -> tuple[int, int]:
    """Read (input, output) tokens from a response, across the provider shapes.

    Why three sources: langchain normalises most providers into usage_metadata, but a
    fake model, an older provider wrapper or a streaming aggregation may expose only
    response_metadata, and a zero there must mean zero, not "not looked for".
    """
    metadata = getattr(message, "usage_metadata", None)
    if isinstance(metadata, dict):
        read = _token_pair(metadata)
        if read is not None:
            return read
    response = getattr(message, "response_metadata", None) or {}
    if isinstance(response, dict):
        for key in ("token_usage", "usage", "usage_metadata"):
            block = response.get(key)
            if isinstance(block, dict):
                read = _token_pair(block)
                if read is not None:
                    return read
    return 0, 0


def _token_pair(block: dict[str, Any]) -> tuple[int, int] | None:
    """Accept both the langchain names and the raw provider names."""
    read_in = block.get("input_tokens", block.get("prompt_tokens"))
    read_out = block.get("output_tokens", block.get("completion_tokens"))
    if isinstance(read_in, int) and isinstance(read_out, int):
        return read_in, read_out
    return None


@dataclass(frozen=True)
class UsageRecord:
    """One model call: who spent it, on what, and what it cost."""

    node: str
    model: str
    provider: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    duration_ms: int
    retries: int = 0

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    def as_total(self) -> dict[str, Any]:
        """The per call view with every run.end field, useful in tests and logs."""
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens,
            "cost_usd": self.cost_usd,
            "model": self.model,
            "provider": self.provider,
        }

    def as_event(self) -> dict[str, Any]:
        """The mid stream usage shape: three numbers, as the contract fixes it."""
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cost_usd": self.cost_usd,
        }

    def as_log(self) -> dict[str, Any]:
        """The per call entry kept in state, so an eval can attribute cost to a node."""
        return {
            "node": self.node,
            "model": self.model,
            "provider": self.provider,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens,
            "cost_usd": self.cost_usd,
            "duration_ms": self.duration_ms,
            "retries": self.retries,
        }


def record_usage(
    message: BaseMessage | None,
    *,
    node: str,
    provider: str,
    model: str,
    duration_ms: int,
    retries: int = 0,
) -> UsageRecord:
    """Build the record for one call from the response the provider returned."""
    read_in, read_out = read_tokens(message) if message is not None else (0, 0)
    price = price_for(provider, model)
    cost = (
        read_in / TOKENS_PER_MTOK * price.input_per_mtok
        + read_out / TOKENS_PER_MTOK * price.output_per_mtok
    )
    return UsageRecord(
        node=node,
        model=model,
        provider=provider,
        input_tokens=read_in,
        output_tokens=read_out,
        cost_usd=round(cost, COST_DECIMALS),
        duration_ms=max(0, int(duration_ms)),
        retries=retries,
    )


def merge_usage(total: dict[str, Any] | None, record: UsageRecord) -> dict[str, Any]:
    """Add one call onto the turn total, keeping the all required shape.

    Why the totals rather than the records: the checkpoint carries one small dict per
    turn, and the per call detail is already in the stream and the log.
    """
    base = dict(total or {})
    merged = empty_usage(record.model, record.provider)
    merged["input_tokens"] = int(base.get("input_tokens", 0)) + record.input_tokens
    merged["output_tokens"] = int(base.get("output_tokens", 0)) + record.output_tokens
    merged["total_tokens"] = merged["input_tokens"] + merged["output_tokens"]
    merged["cost_usd"] = round(
        float(base.get("cost_usd", 0.0)) + record.cost_usd, COST_DECIMALS
    )
    return merged


def shape_usage(total: dict[str, Any] | None, *, model: str, provider: str) -> dict[str, Any]:
    """Force any stored usage into the run.end shape, filling absent fields.

    Why: a turn that ended before a model call (a resumed turn that only placed an
    already confirmed order) still has to report the complete object.
    """
    base = dict(total or {})
    shaped = empty_usage(model, provider)
    shaped["input_tokens"] = _as_int(base.get("input_tokens"))
    shaped["output_tokens"] = _as_int(base.get("output_tokens"))
    # Why recompute instead of copying: the three token fields must agree with each
    # other, and a stored total that disagrees would make the reported numbers lie.
    shaped["total_tokens"] = shaped["input_tokens"] + shaped["output_tokens"]
    cost = base.get("cost_usd", 0.0)
    shaped["cost_usd"] = float(cost) if isinstance(cost, (int, float)) else 0.0
    return shaped


def _as_int(value: Any) -> int:
    return int(value) if isinstance(value, (int, float)) else 0
