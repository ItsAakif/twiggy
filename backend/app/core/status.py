"""Public status surface for the deployed app's status page.

Why public: an evaluator must be able to confirm the deployment is alive, which
model it runs, what the catalogue holds and what the last measured eval run
scored, before spending a session on it. Nothing here is user data: row counts,
labels from settings and the committed eval report only. The eval numbers are
parsed from evals/RESULTS_LAYER2.md, which the eval runner writes itself, so
the page can never quote a number somebody typed by hand.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.db import get_session
from app.core.llm_quota import calls_on, today_utc
from app.core.models import City, Dish, Restaurant
from app.mcp_server.server import MCP_PATH
from app.mcp_server.tools import TOOL_SPECS

router = APIRouter(prefix="/api", tags=["status"])
SessionDep = Annotated[AsyncSession, Depends(get_session)]

APP_VERSION = "0.1.0"
# Process start, captured at import: the app module is imported once per worker
# during startup, so this is the honest "up since" timestamp for the status page.
STARTED_AT = datetime.now(timezone.utc)
RESULTS_PATH = Path(__file__).resolve().parents[2] / "evals" / "RESULTS_LAYER2.md"

# Each pattern reads one line of the runner-written report. The report format is
# machine generated ("nothing here is hand edited"), so a pinned parser is safe;
# a line that stops matching simply drops out of the answer instead of breaking
# the whole status page.
_EVAL_PATTERNS: tuple[tuple[str, str], ...] = (
    ("git_revision", r"^- git revision: (\S+)\s*$"),
    ("finished_utc", r"^- finished \(UTC\): (\S+)\s*$"),
    ("intents_completed", r"^\| intents completed \| (\d+) \|"),
    ("intents_passed", r"^\| intents passed \| (\d+) \|"),
    ("task_success_rate", r"^\| task success rate \| ([\d.]+)% \|"),
    ("constraint_violations", r"^\| constraint violations \(failed oracles\) \| (\d+) \|"),
    ("latency_p50_ms", r"^\| latency p50 \| (\d+) ms \|"),
    ("latency_p95_ms", r"^\| latency p95 \| (\d+) ms \|"),
    ("avg_tool_calls", r"^\| average tool calls per intent \| ([\d.]+) \|"),
)
_INT_KEYS = frozenset(
    {
        "intents_completed",
        "intents_passed",
        "constraint_violations",
        "latency_p50_ms",
        "latency_p95_ms",
    }
)
_FLOAT_KEYS = frozenset({"task_success_rate", "avg_tool_calls"})


def eval_summary(path: Path = RESULTS_PATH) -> dict[str, Any] | None:
    """Parse the committed eval report; None when it is absent or unreadable."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    summary: dict[str, Any] = {"source": path.name}
    for key, pattern in _EVAL_PATTERNS:
        match = re.search(pattern, text, flags=re.MULTILINE)
        if not match:
            continue
        raw = match.group(1)
        if key in _INT_KEYS:
            summary[key] = int(raw)
        elif key in _FLOAT_KEYS:
            summary[key] = float(raw)
        else:
            summary[key] = raw
    return summary if len(summary) > 1 else None


@router.get("/status")
async def get_status(request: Request, session: SessionDep) -> JSONResponse:
    """One public answer about this deployment; the database decides ok/degraded."""
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    llm = {
        "provider": settings.llm_provider,
        "model": settings.llm_model,
        "key_plan": settings.llm_key_plan,
        "daily_free_cap": settings.llm_daily_free_cap,
    }
    try:
        restaurants = await session.scalar(select(func.count()).select_from(Restaurant))
        dishes = await session.scalar(select(func.count()).select_from(Dish))
        cities = list((await session.scalars(select(City.name).order_by(City.name))).all())
        calls_today: int | None = await calls_on(session, today_utc())
    except Exception:
        return JSONResponse(
            status_code=503,
            content={
                "status": "degraded",
                "version": APP_VERSION,
                "server_started_at": STARTED_AT.isoformat(),
                "database": {"engine": "PostgreSQL", "status": "down"},
                "llm": {**llm, "calls_today": None},
            },
        )
    payload: dict[str, Any] = {
        "status": "ok",
        "version": APP_VERSION,
        "server_started_at": STARTED_AT.isoformat(),
        "database": {"engine": "PostgreSQL", "status": "up"},
        "llm": {**llm, "calls_today": calls_today},
        "catalogue": {
            "restaurants": int(restaurants or 0),
            "dishes": int(dishes or 0),
            "cities": cities,
        },
        "mcp": {
            "path": settings.mcp_path or MCP_PATH,
            "tools": [spec.name for spec in TOOL_SPECS],
        },
    }
    summary = eval_summary()
    if summary is not None:
        payload["evals"] = summary
    return JSONResponse(status_code=200, content=payload)
