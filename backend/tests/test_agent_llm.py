"""Unit tests for the model layer: factory failure modes, prices and usage arithmetic.

Why these exist on their own: this increment adds code that nothing else imports yet, so
"the existing suite is green" would say nothing about it. Each test here pins one promise
the rest of the agent relies on - a missing key fails loudly and names the variable, an
unpriced model fails instead of reporting 0.00, a truncated answer is reported as such, and
the usage object always carries every required field.
"""

from __future__ import annotations

from typing import Any

import pytest
from langchain_core.messages import AIMessage

from app.agent.llm import (
    LlmConfigurationError,
    MissingKeyChatModel,
    build_chat_model,
    model_finish_reason,
)
from app.agent.usage import (
    ModelPrice,
    empty_usage,
    merge_usage,
    price_for,
    read_tokens,
    record_usage,
    shape_usage,
)
from app.core.config import MODEL_PRICE_PER_MTOK, Settings


def test_a_missing_key_builds_a_model_that_explains_itself() -> None:
    """The factory never fails at import; the first call names the variable to set.

    Why the key is cleared explicitly: this test is about the missing key path, so it
    must not depend on whether the developer's own .env happens to hold a real key.
    """
    settings = Settings(gemini_api_key=None)

    model = build_chat_model(settings)

    assert isinstance(model, MissingKeyChatModel)
    with pytest.raises(LlmConfigurationError) as failure:
        model.invoke([AIMessage(content="hello")])
    assert "GEMINI_API_KEY" in str(failure.value)
    assert settings.llm_model in str(failure.value)
    # Read the class default, not the resolved value: a developer's .env may override it.
    assert (
        Settings.model_fields["llm_model"].default == "gemini-3.5-flash-lite"
    ), "the default must be a model id a new user can call"


@pytest.mark.parametrize(
    ("provider", "model_name", "field"),
    [
        ("gemini", "gemini-3.5-flash-lite", "gemini_api_key"),
        ("openrouter", "openai/gpt-4o-mini", "openrouter_api_key"),
        ("groq", "llama-3.3-70b-versatile", "groq_api_key"),
    ],
)
def test_each_provider_builds_its_own_model(
    provider: str, model_name: str, field: str
) -> None:
    """One factory, three providers: the graph never names a provider itself."""
    settings = Settings(llm_provider=provider, llm_model=model_name, **{field: "test-key"})

    model = build_chat_model(settings)

    assert type(model).__name__ in {
        "ChatGoogleGenerativeAI",
        "ChatOpenAI",
        "ChatGroq",
    }
    assert not isinstance(model, MissingKeyChatModel)


def test_the_gemini_model_omits_the_thinking_budget_by_default() -> None:
    """gemini-3.5-flash-lite answers thinkingBudget=0 with 400 INVALID_ARGUMENT
    (live API response, 2026-12-23), so the default must leave the field unset
    and let the model keep its own minimal-thinking default."""
    settings = Settings(
        llm_provider="gemini",
        llm_model="gemini-3.5-flash-lite",
        gemini_api_key="test-key",
    )

    model = build_chat_model(settings)

    assert getattr(model, "thinking_budget", None) is None


def test_an_explicit_thinking_budget_is_honored() -> None:
    """A model that accepts an explicit budget can still be pinned to one."""
    settings = Settings(
        llm_provider="gemini",
        llm_model="gemini-3.5-flash-lite",
        gemini_api_key="test-key",
        llm_thinking_budget=256,
    )

    model = build_chat_model(settings)

    assert getattr(model, "thinking_budget", None) == 256


def test_an_empty_thinking_budget_env_line_means_unset() -> None:
    """An empty or blank LLM_THINKING_BUDGET line must not parse as zero."""
    for blank in ("", "   "):
        settings = Settings(
            llm_provider="gemini",
            llm_model="gemini-3.5-flash-lite",
            gemini_api_key="test-key",
            llm_thinking_budget=blank,
        )

        assert settings.llm_thinking_budget is None


def test_an_unpriced_model_fails_instead_of_reporting_zero() -> None:
    """A silent 0.00 in an eval report would be an invented number."""
    with pytest.raises(LlmConfigurationError) as failure:
        price_for("gemini", "gemini-does-not-exist")

    assert "no price configured" in str(failure.value)
    assert "MODEL_PRICE_PER_MTOK" in str(failure.value)


def test_every_configured_model_has_a_positive_price_pair() -> None:
    """The table is the only source of cost, so no entry may be missing or free."""
    for provider, models in MODEL_PRICE_PER_MTOK.items():
        for model, pair in models.items():
            price: ModelPrice = price_for(provider, model)
            assert price.input_per_mtok > 0
            assert price.output_per_mtok > 0
            assert price.model == model
            assert pair[0] == price.input_per_mtok


@pytest.mark.parametrize(
    ("metadata", "expected"),
    [
        ({"finish_reason": "length"}, "length"),
        ({"finish_reason": "MAX_TOKENS"}, "length"),
        ({"finish_reason": "max_output_tokens"}, "length"),
        ({"finish_reason": "safety"}, "aborted"),
        ({"finish_reason": "stop"}, "stop"),
        ({}, "stop"),
        ({"stop_reason": "incomplete"}, "length"),
    ],
)
def test_the_provider_finish_reason_maps_onto_the_contract(
    metadata: dict[str, Any], expected: str
) -> None:
    """The stream may only say stop, length or aborted."""
    message = AIMessage(content="x", response_metadata=metadata)

    assert model_finish_reason(message) == expected


def test_tokens_are_read_from_the_message_not_estimated() -> None:
    """Two provider shapes are read; a message with none reports zero, never a guess."""
    direct = AIMessage(
        content="x",
        usage_metadata={"input_tokens": 11, "output_tokens": 5, "total_tokens": 16},
    )
    nested = AIMessage(
        content="x",
        response_metadata={"token_usage": {"prompt_tokens": 7, "completion_tokens": 3}},
    )
    empty = AIMessage(content="x")

    assert read_tokens(direct) == (11, 5)
    assert read_tokens(nested) == (7, 3)
    assert read_tokens(empty) == (0, 0)


def test_a_usage_record_costs_the_configured_pair() -> None:
    """Cost is measured input times price plus output times price, to eight decimals."""
    message = AIMessage(
        content="x",
        usage_metadata={"input_tokens": 1_000_000, "output_tokens": 1_000_000, "total_tokens": 2_000_000},
    )

    record = record_usage(
        message,
        node="agent",
        provider="gemini",
        model="gemini-3.5-flash-lite",
        duration_ms=1234,
        retries=2,
    )

    assert record.cost_usd == pytest.approx(0.10 + 0.40)
    assert record.total_tokens == 2_000_000
    log = record.as_log()
    assert set(log) == {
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
    assert log["retries"] == 2
    assert log["node"] == "agent"
    assert record.as_event() == {
        "input_tokens": 1_000_000,
        "output_tokens": 1_000_000,
        "cost_usd": pytest.approx(0.50),
    }


def test_merging_and_shaping_always_produce_the_all_required_object() -> None:
    """run.end carries six fields, and its three token counts must agree."""
    record = record_usage(
        AIMessage(
            content="x",
            usage_metadata={"input_tokens": 100, "output_tokens": 50, "total_tokens": 150},
        ),
        node="router",
        provider="gemini",
        model="gemini-3.5-flash-lite",
        duration_ms=10,
    )

    merged = merge_usage(None, record)
    assert set(merged) == {
        "input_tokens",
        "output_tokens",
        "total_tokens",
        "cost_usd",
        "model",
        "provider",
    }
    assert merged["total_tokens"] == merged["input_tokens"] + merged["output_tokens"]
    again = merge_usage(merged, record)
    assert again["input_tokens"] == 200
    assert again["total_tokens"] == 300

    shaped = shape_usage({"input_tokens": 5, "cost_usd": 0.25}, model="m", provider="p")
    assert shaped == {
        "input_tokens": 5,
        "output_tokens": 0,
        "total_tokens": 5,
        "cost_usd": 0.25,
        "model": "m",
        "provider": "p",
    }
    assert empty_usage("m", "p")["total_tokens"] == 0
    assert shape_usage(None, model="m", provider="p")["cost_usd"] == 0.0
