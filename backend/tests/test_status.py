"""The public status surface: one honest answer about this deployment.

Why these tests exist: the status page quotes catalogue counts, the MCP tool
list and the last eval run's numbers to evaluators, so each must come from the
live database, the tool registry and the committed report, never from a
hand-typed string. The parser tests pin the report format the runner writes.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

from app.core.db import get_session
from app.core.status import eval_summary

MCP_TOOLS = [
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
]
SIX_CITIES = ["Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"]


async def test_status_reports_ok_without_a_token(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    response = await client.get("/api/status")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"]
    assert datetime.fromisoformat(body["server_started_at"])
    assert body["database"] == {"engine": "PostgreSQL", "status": "up"}


async def test_status_counts_come_from_the_seeded_database(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    body = (await client.get("/api/status")).json()
    catalogue = body["catalogue"]
    assert catalogue["restaurants"] == 120
    assert catalogue["dishes"] == 3000
    assert catalogue["cities"] == SIX_CITIES


async def test_status_lists_the_mcp_tools_from_the_registry(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    body = (await client.get("/api/status")).json()
    assert body["mcp"]["path"] == "/mcp"
    assert body["mcp"]["tools"] == MCP_TOOLS


async def test_status_carries_the_llm_labels_and_tally(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    body = (await client.get("/api/status")).json()
    llm = body["llm"]
    assert llm["provider"] == "gemini"
    assert llm["model"]
    assert llm["key_plan"] in {"free", "paid"}
    assert llm["daily_free_cap"] > 0
    assert isinstance(llm["calls_today"], int) and llm["calls_today"] >= 0


async def test_status_quotes_the_committed_eval_run(
    seeded_db: None, client: httpx.AsyncClient
) -> None:
    """The evals block must mirror the runner-written report, not a typed string."""
    body = (await client.get("/api/status")).json()
    evals = body["evals"]
    assert evals["source"] == "RESULTS_LAYER2.md"
    assert evals["intents_completed"] == 40
    assert evals["intents_passed"] == 40
    assert evals["constraint_violations"] == 0
    assert evals["task_success_rate"] == 100.0
    assert evals["git_revision"]
    assert evals["latency_p50_ms"] > 0
    assert evals["latency_p95_ms"] >= evals["latency_p50_ms"]


class BrokenStatusSession:
    """Session stub whose reads fail, used to exercise the 503 branch."""

    async def scalar(self, *_args: object, **_kwargs: object) -> None:
        raise RuntimeError("database unavailable")

    async def scalars(self, *_args: object, **_kwargs: object) -> None:
        raise RuntimeError("database unavailable")


async def test_status_reports_degraded_when_the_database_is_down(
    seeded_db: None, app: FastAPI
) -> None:
    async def broken_session():
        yield BrokenStatusSession()

    app.dependency_overrides[get_session] = broken_session
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://twiggy.test") as http:
        response = await http.get("/api/status")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "degraded"
    assert body["database"]["status"] == "down"
    # The labels survive an outage so an evaluator still sees the model and cap.
    assert body["llm"]["model"]
    assert body["llm"]["calls_today"] is None


def test_eval_summary_reads_the_runner_format(tmp_path: Path) -> None:
    report = tmp_path / "RESULTS_LAYER2.md"
    report.write_text(
        "- git revision: abc1234\n"
        "- finished (UTC): 2026-12-26T11:22:28Z\n"
        "| intents completed | 40 |\n"
        "| intents passed | 39 |\n"
        "| task success rate | 97.5% |\n"
        "| constraint violations (failed oracles) | 1 |\n"
        "| latency p50 | 4464 ms |\n"
        "| latency p95 | 21096 ms |\n"
        "| average tool calls per intent | 3.05 |\n",
        encoding="utf-8",
    )
    summary = eval_summary(report)
    assert summary is not None
    assert summary["git_revision"] == "abc1234"
    assert summary["intents_passed"] == 39
    assert summary["task_success_rate"] == 97.5
    assert summary["constraint_violations"] == 1
    assert summary["avg_tool_calls"] == 3.05


def test_eval_summary_drops_lines_that_stop_matching(tmp_path: Path) -> None:
    report = tmp_path / "RESULTS_LAYER2.md"
    report.write_text("| intents completed | 40 |\n| a new metric | 7 |\n", encoding="utf-8")
    summary = eval_summary(report)
    assert summary == {"source": "RESULTS_LAYER2.md", "intents_completed": 40}


def test_eval_summary_is_none_when_the_report_is_missing(tmp_path: Path) -> None:
    assert eval_summary(tmp_path / "nope.md") is None
    empty = tmp_path / "empty.md"
    empty.write_text("nothing parseable\n", encoding="utf-8")
    assert eval_summary(empty) is None
