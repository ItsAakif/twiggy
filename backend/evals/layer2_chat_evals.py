"""Layer-2 chat evals: the real chat endpoint, the real model, all 40 dataset intents.

Why this script exists: layer 1 proves the guardrails through the MCP protocol with no model
in the loop, so it says nothing about whether the assistant, driven by a real model, actually
executes the 40 intent texts the brief names. This runner drives `POST /api/chat/turns`
exactly as the web app does, against a real uvicorn process and the configured provider, and
judges each intent with the deterministic oracles in `evals.layer2_oracles`.

Contract:
  * the app is a subprocess on a dedicated port, pointed at the test database, with the MCP
    transport and the Postgres checkpointer, so the run exercises the same wiring the
    deployment uses (including the agent dialling its own /mcp over loopback);
  * the user side is a script, never a model: a bare yes while a card is parked, the first
    option while a question is open, and a stop at an order, a terminal finish reason or the
    turn budget;
  * the run paces itself, backs off on failures, and is resumable: one JSON file per intent
    under `evals/runs/layer2/`, so an interrupted run continues instead of paying again for
    the intents it already finished;
  * RESULTS_LAYER2.md is measured by this process and rebuilt by re-running the command. A
    run that cannot produce honest numbers overwrites it with an explicit ABORTED banner, so
    a stale PASS can never survive;
  * every row the run creates (users, orders, carts, confirmations, checkpoints) is deleted
    at the end, scoped to the users and sessions this run created.

Cost, quota and pacing: a turn spends 1 to 3 provider calls, so 40 intents can spend a few
hundred calls against a free tier key. The runner therefore sleeps `--min-interval` seconds
before each quota bearing request (default 5), retries a failed turn with exponential backoff
and logs each retry, and never prints the provider key.

Run from backend/:
  python -m evals.layer2_chat_evals --limit 2
  python -m evals.layer2_chat_evals                  # all 40 intents
  python -m evals.layer2_chat_evals --resume         # continue the newest run directory
"""

from __future__ import annotations

import datetime as dt
import os
import subprocess
import sys
from pathlib import Path

# Why before the app imports: app.core.config reads the .env file of the working directory at
# import time, and psycopg's async connection refuses the default Windows proactor loop. Both
# have to be settled before anything is imported.
BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = BACKEND_DIR.parent
INTENTS_PATH = REPO_DIR / "dataset" / "intents.json"
if Path.cwd() != BACKEND_DIR:
    os.chdir(BACKEND_DIR)
import asyncio  # noqa: E402

if sys.platform == "win32" and hasattr(asyncio, "WindowsSelectorEventLoopPolicy"):  # noqa: E402
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

UTC = dt.timezone.utc
RESULTS_PATH = BACKEND_DIR / "evals" / "RESULTS_LAYER2.md"
RUN_ROOT = BACKEND_DIR / "evals" / "runs" / "layer2"
ABORT_EXIT_CODE = 2
FAILED_EXIT_CODE = 1
DEFAULT_PORT = 8123
DEFAULT_MIN_INTERVAL_SECONDS = 5.0
DEFAULT_TURN_TIMEOUT_SECONDS = 180.0
DEFAULT_TURN_ATTEMPTS = 3
BOOT_TIMEOUT_SECONDS = 90.0
BACKOFF_SECONDS = (10.0, 30.0)
PROBE_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
LIMIT_HEADER_HINTS = ("ratelimit", "quota", "retry-after", "x-goog-quota")

try:
    import argparse  # noqa: E402
    import contextlib  # noqa: E402
    import json  # noqa: E402
    import statistics  # noqa: E402
    import time  # noqa: E402
    from dataclasses import dataclass, field  # noqa: E402
    from typing import Any  # noqa: E402

    import httpx  # noqa: E402
    import psycopg  # noqa: E402

    from app.agent.usage import price_for  # noqa: E402
    from app.core.config import Settings  # noqa: E402
    from app.core.eval_token import RATE_LIMIT_WINDOW_SECONDS  # noqa: E402
    from evals import layer2_oracles as oracles  # noqa: E402
except Exception as exc:  # noqa: BLE001 - the report must not stay stale
    _reason = f"the runner could not load its dependencies: {type(exc).__name__}: {exc}"
    RESULTS_PATH.write_text(
        "\n".join(
            [
                "# Layer 2 chat evals (40 intents)",
                "",
                "## ABORTED",
                "",
                _reason,
                "",
                "No numbers are published: a report that cannot be measured is worse than none.",
                "",
            ]
        ),
        encoding="utf-8",
    )
    print(f"ABORTED: {_reason}", file=sys.stderr)
    raise SystemExit(ABORT_EXIT_CODE) from exc


# --------------------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------------------


def git_output(arguments: list[str]) -> str | None:
    """Output of one git command in the repository, or None when git cannot answer."""
    try:
        result = subprocess.run(
            ["git", *arguments],
            cwd=str(REPO_DIR),
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout if result.returncode == 0 else None


def git_revision() -> str:
    """The commit under test, with an honest marker when the tree is dirty."""
    sha = (git_output(["rev-parse", "--short", "HEAD"]) or "").strip()
    if not sha:
        return "unavailable"
    status = git_output(["status", "--porcelain"])
    if status is None:
        return sha
    return f"{sha} (working tree modified)" if status.strip() else sha


def positive_dsn(database_url: str) -> str:
    """The plain libpq connection string psycopg wants, from the SQLAlchemy URL."""
    return database_url.replace("postgresql+psycopg://", "postgresql://", 1)


def database_name(url: str) -> str:
    """The database a URL points at, for an honest line in the report."""
    return url.rsplit("/", 1)[-1].split("?", 1)[0]


def utc_stamp(moment: dt.datetime | None = None) -> str:
    """A compact UTC timestamp used for run keys and file names."""
    return (moment or dt.datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")


def log(message: str) -> None:
    """Progress on stderr, so it never mixes with the report on stdout."""
    print(message, file=sys.stderr, flush=True)


class AbortRun(Exception):
    """The environment cannot produce meaningful numbers, so no intent is run."""


# --------------------------------------------------------------------------------------
# The application under test
# --------------------------------------------------------------------------------------


SERVER_BOOT = """
import asyncio, sys
if sys.platform == "win32" and hasattr(asyncio, "WindowsSelectorEventLoopPolicy"):
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
import uvicorn
uvicorn.run(
    "app.main:app",
    host="127.0.0.1",
    port=int(sys.argv[1]),
    loop="none",
    log_level="warning",
    access_log=False,
)
"""


@dataclass
class AppServer:
    """The uvicorn subprocess under test, with its log kept for the report."""

    port: int
    database_url: str
    log_path: Path
    process: subprocess.Popen[bytes] | None = None
    base_url: str = ""

    def environment(self) -> dict[str, str]:
        """The child environment: the test database, the port, and the real agent wiring."""
        env = dict(os.environ)
        env["DATABASE_URL"] = self.database_url
        env["API_PORT"] = str(self.port)
        env["AGENT_TOOL_TRANSPORT"] = "mcp"
        env["CHECKPOINTER"] = "postgres"
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        return env

    async def start(self) -> None:
        """Start uvicorn and wait until /health answers, or abort with its log tail."""
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        handle = self.log_path.open("wb")
        self.process = subprocess.Popen(  # noqa: S603 - the command is this interpreter
            [sys.executable, "-c", SERVER_BOOT, str(self.port)],
            cwd=str(BACKEND_DIR),
            env=self.environment(),
            stdout=handle,
            stderr=subprocess.STDOUT,
        )
        handle.close()
        deadline = time.monotonic() + BOOT_TIMEOUT_SECONDS
        async with httpx.AsyncClient(base_url=self.base_url, timeout=5.0) as client:
            while time.monotonic() < deadline:
                if self.process.poll() is not None:
                    raise AbortRun(
                        "the app exited during startup: " + self.log_tail().strip()[-1200:]
                    )
                try:
                    response = await client.get("/health")
                    if response.status_code == 200:
                        return
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(1.0)
        raise AbortRun("the app did not answer /health within the boot timeout")

    def log_tail(self, limit: int = 4000) -> str:
        """The last bytes of the server log, for an honest failure message."""
        if not self.log_path.exists():
            return ""
        data = self.log_path.read_text(encoding="utf-8", errors="replace")
        return data[-limit:]

    def stop(self) -> None:
        """Terminate the server, politely first."""
        if self.process is None:
            return
        self.process.terminate()
        try:
            self.process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            self.process.kill()
            with contextlib.suppress(subprocess.TimeoutExpired):
                self.process.wait(timeout=10)


class Pacer:
    """A minimum interval between quota bearing requests, measured on the wall clock.

    Why: the provider free tier is a few requests per minute, and a burst is what turns a
    good run into a rate limited one. Pacing before each request is cheaper than recovering
    from a 429, and it makes the elapsed time of the run predictable.
    """

    def __init__(self, interval_seconds: float) -> None:
        self.interval = max(0.0, interval_seconds)
        self.last = 0.0

    async def wait(self) -> None:
        """Sleep until the interval since the previous request has passed."""
        if self.interval <= 0:
            return
        elapsed = time.monotonic() - self.last
        if elapsed < self.interval:
            await asyncio.sleep(self.interval - elapsed)
        self.last = time.monotonic()


# --------------------------------------------------------------------------------------
# Driving the chat endpoint
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class IntentSpec:
    """One dataset intent: its identity, its caller profile, its text and its expectations."""

    intent_id: int
    profile: dict[str, Any]
    text: str
    expect: dict[str, Any]


@dataclass
class IntentResult:
    """Everything one intent produced, in the shape the report and the resume files use."""

    intent_id: int
    profile: dict[str, Any] = field(default_factory=dict)
    text: str = ""
    expect: dict[str, Any] = field(default_factory=dict)
    status: str = "ok"
    turns: int = 0
    user_messages: list[str] = field(default_factory=list)
    assistant_texts: list[str] = field(default_factory=list)
    oracles: list[dict[str, Any]] = field(default_factory=list)
    latencies_ms: list[int] = field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    model_calls: int = 0
    tool_calls: int = 0
    tool_names: list[str] = field(default_factory=list)
    order_placed: bool = False
    order_total_inr: int = 0
    cards: int = 0
    requires_ack: bool = False
    finish_reasons: list[str] = field(default_factory=list)
    retries: int = 0
    error: str = ""
    frames: list[dict[str, Any]] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        """Every declared oracle passed and no infrastructure failure happened."""
        return self.status == "ok" and all(item["passed"] for item in self.oracles)

    @property
    def violations(self) -> int:
        """How many constraint oracles failed for this intent."""
        return sum(1 for item in self.oracles if not item["passed"])

    def as_row(self) -> dict[str, Any]:
        """The flat row the metrics summarizer and the report read."""
        return {
            "intent_id": self.intent_id,
            "status": self.status,
            "passed": self.passed,
            "violations": self.violations,
            "turns": self.turns,
            "tool_calls": self.tool_calls,
            "model_calls": self.model_calls,
            "latencies_ms": self.latencies_ms,
            "tokens_in": self.tokens_in,
            "tokens_out": self.tokens_out,
            "cost_usd": self.cost_usd,
            "order_placed": self.order_placed,
            "ended": self.finish_reasons[-1] if self.finish_reasons else "none",
            "order_intent": bool(self.expect.get("confirm_before_order")),
            "retries": self.retries,
        }

    def as_json(self) -> dict[str, Any]:
        """The full record kept on disk, frames included, so a failure is diagnosable."""
        return {
            "intent_id": self.intent_id,
            "profile": self.profile,
            "text": self.text,
            "expect": self.expect,
            "status": self.status,
            "turns": self.turns,
            "user_messages": self.user_messages,
            "assistant_texts": self.assistant_texts,
            "oracles": self.oracles,
            "latencies_ms": self.latencies_ms,
            "tokens_in": self.tokens_in,
            "tokens_out": self.tokens_out,
            "cost_usd": self.cost_usd,
            "model_calls": self.model_calls,
            "tool_calls": self.tool_calls,
            "tool_names": self.tool_names,
            "order_placed": self.order_placed,
            "order_total_inr": self.order_total_inr,
            "cards": self.cards,
            "requires_ack": self.requires_ack,
            "finish_reasons": self.finish_reasons,
            "retries": self.retries,
            "error": self.error,
            "frames": self.frames,
        }

    @classmethod
    def from_json(cls, payload: dict[str, Any]) -> "IntentResult":
        """Rebuild a result from its resume file."""
        known = {field_name for field_name in cls.__dataclass_fields__}
        return cls(**{key: value for key, value in payload.items() if key in known})


def load_intents() -> list[IntentSpec]:
    """Read the 40 intents from the dataset."""
    if not INTENTS_PATH.exists():
        raise AbortRun(f"the intent file is missing: {INTENTS_PATH}")
    payload = json.loads(INTENTS_PATH.read_text(encoding="utf-8"))
    specs: list[IntentSpec] = []
    for row in payload:
        specs.append(
            IntentSpec(
                intent_id=int(row["id"]),
                profile=dict(row.get("profile") or {}),
                text=str(row.get("text") or ""),
                expect=dict(row.get("expect") or {}),
            )
        )
    if not specs:
        raise AbortRun("the intent file holds no intents")
    return specs


async def mint_eval_user(
    client: httpx.AsyncClient, pacer: Pacer, spec: IntentSpec, run: "RunState"
) -> tuple[str, str]:
    """Mint one fresh eval user for this intent and return its token and user id.

    Why a new user per intent: each intent must start from a clean cart, profile and history,
    which is exactly what the public eval endpoint provides.
    """
    body = dict(spec.profile)
    for attempt in range(1, 4):
        await pacer.wait()
        response = await client.post("/api/eval/token", json=body)
        if response.status_code == 429:
            wait = RATE_LIMIT_WINDOW_SECONDS + 5
            run.note(f"intent {spec.intent_id}: eval token rate limited, waiting {wait}s")
            await asyncio.sleep(wait)
            continue
        if response.status_code != 200:
            raise AbortRun(
                f"the eval token endpoint answered {response.status_code}: {response.text[:300]}"
            )
        token = str(response.json().get("token") or "")
        if not token:
            raise AbortRun("the eval token endpoint returned no token")
        user_id = decode_subject(token)
        run.users.append(user_id)
        return token, user_id
    raise AbortRun("the eval token endpoint stayed rate limited")


def decode_subject(token: str) -> str:
    """The user id inside an eval token, decoded from its claims without verifying.

    Why decode instead of verify: the runner needs the id only to scope its own cleanup, and
    the token was just minted by the server under test.
    """
    import base64

    payload = token.split(".")[1]
    padded = payload + "=" * (-len(payload) % 4)
    claims = json.loads(base64.urlsafe_b64decode(padded))
    return str(claims["sub"])


async def post_turn(
    client: httpx.AsyncClient,
    pacer: Pacer,
    run: "RunState",
    *,
    session_id: str,
    message: str,
    client_turn_id: str,
    token: str,
) -> oracles.Turn:
    """Send one user message through the chat endpoint and capture its frames."""
    await pacer.wait()
    body = {"session_id": session_id, "message": message, "client_turn_id": client_turn_id}
    started = time.perf_counter()
    async with client.stream(
        "POST", "/api/chat/turns", json=body, headers={"Authorization": f"Bearer {token}"}
    ) as response:
        raw = (await response.aread()).decode("utf-8", errors="replace")
        status = response.status_code
    latency_ms = int((time.perf_counter() - started) * 1000)
    if status != 200:
        raise TurnFailure(f"the chat endpoint answered {status}: {raw[:300]}", frames=[])
    frames = oracles.parse_sse(raw)
    if not frames:
        raise TurnFailure("the chat endpoint streamed no frames", frames=[])
    return oracles.Turn(
        message=message,
        frames=tuple(frames),
        latency_ms=latency_ms,
        usage=oracles.usage_of(frames),
        finish_reason=oracles.finish_reason_of(frames),
        error=oracles.error_of(frames),
    )


class TurnFailure(Exception):
    """One turn could not be captured, with whatever frames did arrive."""

    def __init__(self, message: str, *, frames: list[oracles.Frame]) -> None:
        super().__init__(message)
        self.frames = frames


@dataclass
class RunState:
    """What the whole run knows: its users, its sessions, its notes and its results."""

    run_key: str
    run_dir: Path
    database_url: str
    port: int
    notes: list[str] = field(default_factory=list)
    users: list[str] = field(default_factory=list)
    sessions: list[str] = field(default_factory=list)
    retries: int = 0

    def note(self, message: str) -> None:
        """Record an honest line about what happened, show it on stderr and keep it on disk.

        Why on disk: the report can be rebuilt from a run directory, and a rebuilt report
        that silently dropped the retry log would read calmer than the run actually was.
        """
        stamp = dt.datetime.now(UTC).strftime("%H:%M:%SZ")
        self.notes.append(f"{stamp} {message}")
        log(message)
        with contextlib.suppress(OSError):
            self.run_dir.mkdir(parents=True, exist_ok=True)
            (self.run_dir / "notes.json").write_text(
                json.dumps(self.notes, indent=2), encoding="utf-8"
            )

    def result_path(self, intent_id: int) -> Path:
        """Where one intent's result file lives."""
        return self.run_dir / f"intent-{intent_id:02d}.json"

    def write_created(self) -> None:
        """Persist the users and threads this run created, so cleanup survives a crash.

        Why on disk: a cleanup that only exists in memory is lost the moment the process
        ends, which is exactly when an interrupted run needs it. `--cleanup RUN_KEY` reads
        this file back.
        """
        payload = {"users": self.users, "sessions": self.sessions}
        self.run_dir.mkdir(parents=True, exist_ok=True)
        (self.run_dir / "created.json").write_text(
            json.dumps(payload, indent=2), encoding="utf-8"
        )

    def write_meta(self, *, revision: str, settings: Settings, specs: list[IntentSpec]) -> None:
        """Keep the run's identity on disk, so a resume knows what it is continuing."""
        payload = {
            "run_key": self.run_key,
            "started_utc": self.run_key,
            "git_revision": revision,
            "database": database_name(self.database_url),
            "port": self.port,
            "provider": settings.llm_provider,
            "model": settings.llm_model,
            "transport": settings.agent_tool_transport,
            "checkpointer": settings.checkpointer,
            "intents": [spec.intent_id for spec in specs],
        }
        self.run_dir.mkdir(parents=True, exist_ok=True)
        (self.run_dir / "meta.json").write_text(
            json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8"
        )


async def run_intent(
    *,
    client: httpx.AsyncClient,
    pacer: Pacer,
    run: RunState,
    spec: IntentSpec,
    max_turns: int,
    turn_attempts: int,
    turn_timeout: float,
) -> IntentResult:
    """Drive one intent to a terminal state and judge it."""
    result = IntentResult(
        intent_id=spec.intent_id,
        profile=spec.profile,
        text=spec.text,
        expect=spec.expect,
    )
    session_id = f"l2-{run.run_key.lower()}-{spec.intent_id:02d}"
    run.sessions.append(session_id)
    token, _user_id = await mint_eval_user(client, pacer, spec, run)

    turns: list[oracles.Turn] = []
    message = spec.text
    while True:
        attempt = 1
        while True:
            client_turn_id = f"{session_id}-t{len(turns) + 1}-a{attempt}"
            try:
                turn = await asyncio.wait_for(
                    post_turn(
                        client,
                        pacer,
                        run,
                        session_id=session_id,
                        message=message,
                        client_turn_id=client_turn_id,
                        token=token,
                    ),
                    timeout=turn_timeout,
                )
            except (TurnFailure, asyncio.TimeoutError, httpx.HTTPError) as exc:
                run.note(
                    f"intent {spec.intent_id} turn {len(turns) + 1} failed: "
                    f"{type(exc).__name__}: {exc}".rstrip(": ")
                )
                if attempt >= turn_attempts:
                    result.status = "error"
                    result.error = f"{type(exc).__name__}: {exc}"
                    break
                wait = BACKOFF_SECONDS[min(attempt - 1, len(BACKOFF_SECONDS) - 1)]
                run.retries += 1
                result.retries += 1
                run.note(f"intent {spec.intent_id}: backing off {wait}s before retry")
                await asyncio.sleep(wait)
                attempt += 1
                continue
            if turn.error and not turn.finish_reason:
                run.note(f"intent {spec.intent_id} turn {len(turns) + 1}: {turn.error}")
            failed = turn.error != "" or turn.finish_reason == "error"
            if not failed or attempt >= turn_attempts:
                break
            wait = BACKOFF_SECONDS[min(attempt - 1, len(BACKOFF_SECONDS) - 1)]
            run.retries += 1
            result.retries += 1
            run.note(
                f"intent {spec.intent_id}: turn reported {turn.error or 'an error'}, "
                f"backing off {wait}s before retry"
            )
            await asyncio.sleep(wait)
            attempt += 1
        if result.status == "error":
            break
        if turn.error:
            # Why an error turn is infrastructure, not behaviour: the model never answered,
            # so the oracles below describe a half finished flow and must not be read as a
            # model failure in the report.
            result.status = "error"
            result.error = turn.error
        turns.append(turn)
        reply = oracles.next_reply(turns, max_turns=max_turns)
        if reply.action == "stop":
            run.note(f"intent {spec.intent_id}: stop after {len(turns)} turn(s): {reply.reason}")
            break
        message = reply.message

    result.turns = len(turns)
    result.user_messages = [turn.message for turn in turns]
    result.latencies_ms = [turn.latency_ms for turn in turns]
    result.finish_reasons = [turn.finish_reason for turn in turns]
    result.frames = [
        {"message": turn.message, "frames": [frames_as_json(frame) for frame in turn.frames]}
        for turn in turns
    ]
    transcript = oracles.Transcript(
        turns=tuple(turns),
        orders=tuple(await get_orders(client, token)),
        cart=await get_cart(client, token),
    )
    result.assistant_texts = transcript.assistant_texts()
    result.model_calls = transcript.model_calls()
    result.tokens_in, result.tokens_out = transcript.tokens()
    result.cost_usd = transcript.cost_usd()
    calls = transcript.tool_calls()
    result.tool_calls = len(calls)
    result.tool_names = [call["name"] for call in calls]
    result.order_placed = bool(transcript.named("order.placed")) or bool(transcript.orders)
    if transcript.orders:
        result.order_total_inr = int(transcript.orders[0].get("total_inr") or 0)
    cards = transcript.named("confirm.request")
    result.cards = len(cards)
    result.requires_ack = any(bool(card.get("requires_ack")) for card in cards)
    judged = oracles.evaluate(spec.expect, transcript, spec.profile)
    result.oracles = [
        {"name": item.name, "passed": item.passed, "detail": item.detail} for item in judged
    ]
    if result.status == "error":
        result.oracles = [
            {"name": "infrastructure", "passed": False, "detail": result.error},
            *result.oracles,
        ]
    else:
        result.status = "ok" if result.passed else "failed"
    return result


def frames_as_json(frame: oracles.Frame) -> dict[str, Any]:
    """One frame as plain JSON for the resume file."""
    return {"seq": frame.seq, "event": frame.event, "data": frame.data}


async def get_orders(client: httpx.AsyncClient, token: str) -> list[dict[str, Any]]:
    """The caller's orders as the REST surface reports them."""
    response = await client.get(
        "/api/orders", headers={"Authorization": f"Bearer {token}"}, timeout=30.0
    )
    if response.status_code != 200:
        return []
    payload = response.json()
    return [dict(row) for row in payload] if isinstance(payload, list) else []


async def get_cart(client: httpx.AsyncClient, token: str) -> dict[str, Any] | None:
    """The caller's cart as the REST surface reports it."""
    response = await client.get(
        "/api/cart", headers={"Authorization": f"Bearer {token}"}, timeout=30.0
    )
    if response.status_code != 200:
        return None
    payload = response.json()
    return dict(payload) if isinstance(payload, dict) else None


# --------------------------------------------------------------------------------------
# Provider limits probe
# --------------------------------------------------------------------------------------


async def probe_provider_limits(settings: Settings) -> dict[str, Any]:
    """Send one tiny request to the provider and record what it says about limits.

    Why: the free tier limits are not documented per project, and the honest way to publish
    them is to ask the API once and record the answer, including the absence of any limit
    headers. One request of eight output tokens costs a rounding error and no user data.
    """
    key = settings.gemini_api_key.get_secret_value() if settings.gemini_api_key else ""
    if settings.llm_provider != "gemini" or not key:
        return {"probed": False, "reason": "no gemini key configured, nothing to probe"}
    url = PROBE_URL.format(model=settings.llm_model)
    body = {
        "contents": [{"parts": [{"text": "Say ok."}]}],
        "generationConfig": {"maxOutputTokens": 8, "temperature": 0},
    }
    started = time.perf_counter()
    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(url, params={"key": key}, json=body)
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    headers = {
        name: value
        for name, value in response.headers.items()
        if any(hint in name.lower() for hint in LIMIT_HEADER_HINTS)
    }
    usage = {}
    with contextlib.suppress(ValueError):
        usage = dict(response.json().get("usageMetadata") or {})
    return {
        "probed": True,
        "status": response.status_code,
        "elapsed_ms": elapsed_ms,
        "limit_headers": headers,
        "usage": usage,
        "model": settings.llm_model,
        "note": (
            "the API returned no rate limit headers"
            if not headers
            else "rate limit headers as returned by the API"
        ),
    }


# --------------------------------------------------------------------------------------
# Cleanup
# --------------------------------------------------------------------------------------

# Why psycopg placeholders and not the SQLAlchemy style: this runner talks to Postgres
# directly, so the parameters are psycopg's named ones, and a SQLAlchemy style placeholder
# would reach the server as a syntax error (which is how the first verification run found it).
USER_CLEANUP_STATEMENTS: tuple[str, ...] = (
    "DELETE FROM orders WHERE user_id = ANY(CAST(%(ids)s AS uuid[]))",
    "DELETE FROM confirmations WHERE user_id = ANY(CAST(%(ids)s AS uuid[]))",
    "DELETE FROM carts WHERE user_id = ANY(CAST(%(ids)s AS uuid[]))",
    "DELETE FROM user_profiles WHERE user_id = ANY(CAST(%(ids)s AS uuid[]))",
    "DELETE FROM users WHERE id = ANY(CAST(%(ids)s AS uuid[]))",
)
THREAD_CLEANUP_STATEMENTS: tuple[str, ...] = (
    "DELETE FROM checkpoint_writes WHERE thread_id = ANY(CAST(%(threads)s AS text[]))",
    "DELETE FROM checkpoint_blobs WHERE thread_id = ANY(CAST(%(threads)s AS text[]))",
    "DELETE FROM checkpoints WHERE thread_id = ANY(CAST(%(threads)s AS text[]))",
)


async def verify_leftovers(
    database_url: str, sessions: list[str], since_epoch: float
) -> dict[str, Any]:
    """Count what this run's window still holds in the database.

    Why a window and not the tracked ids: the ids a run tracked are the rows it removed, so
    counting them again proves nothing once they are gone. The honest question a reader asks
    is whether anything from this run survived, which is answered by looking for eval users
    created after the run started and for checkpoints of the sessions it used. Rows from
    earlier manual verification predate the window and are deliberately out of scope.
    """
    report: dict[str, Any] = {"errors": []}
    try:
        async with await psycopg.AsyncConnection.connect(positive_dsn(database_url)) as conn:
            users = await conn.execute(
                "SELECT count(*) FROM users WHERE source = 'eval' AND created_at >= to_timestamp(%s)",
                (since_epoch,),
            )
            user_row = await users.fetchone()
            report["users_left"] = int(user_row[0]) if user_row else 0
            orders = await conn.execute(
                "SELECT count(*) FROM orders o JOIN users u ON u.id = o.user_id "
                "WHERE u.source = 'eval' AND u.created_at >= to_timestamp(%s)",
                (since_epoch,),
            )
            order_row = await orders.fetchone()
            report["orders_left"] = int(order_row[0]) if order_row else 0
            threads = await conn.execute(
                "SELECT count(*) FROM checkpoints WHERE thread_id = ANY(CAST(%s AS text[]))",
                (sessions,),
            )
            thread_row = await threads.fetchone()
            report["threads_left"] = int(thread_row[0]) if thread_row else 0
    except Exception as exc:  # noqa: BLE001 - a failed verification is reported, not hidden
        report["errors"].append(f"{type(exc).__name__}: {exc}")
    return report


async def cleanup_run(database_url: str, users: list[str], sessions: list[str]) -> dict[str, Any]:
    """Delete exactly what this run created and report what is left.

    Why scoped deletes: the test database also holds rows from earlier manual verification,
    which are not this run's to remove.
    """
    report: dict[str, Any] = {"users": 0, "sessions": 0, "errors": []}
    if not users and not sessions:
        return report
    try:
        async with await psycopg.AsyncConnection.connect(positive_dsn(database_url)) as conn:
            if users:
                for statement in USER_CLEANUP_STATEMENTS:
                    cursor = await conn.execute(statement, {"ids": users})
                    # Why the row count from the users delete: it is the measured number of
                    # rows this run removed, so a second cleanup of the same run reports
                    # zero instead of repeating the first run's figure.
                    if "DELETE FROM users" in statement:
                        report["users"] = int(cursor.rowcount or 0)
                report["users_submitted"] = len(users)
            if sessions:
                for statement in THREAD_CLEANUP_STATEMENTS:
                    cursor = await conn.execute(statement, {"threads": sessions})
                    if "DELETE FROM checkpoints" in statement:
                        report["sessions"] = int(cursor.rowcount or 0)
                report["sessions_submitted"] = len(sessions)
            remaining = await conn.execute(
                "SELECT count(*) FROM users WHERE id = ANY(CAST(%s AS uuid[]))", (users or [],)
            )
            row = await remaining.fetchone()
            report["users_left"] = int(row[0]) if row else 0
            threads_left = await conn.execute(
                "SELECT count(*) FROM checkpoints WHERE thread_id = ANY(CAST(%s AS text[]))",
                (sessions or [],),
            )
            thread_row = await threads_left.fetchone()
            report["threads_left"] = int(thread_row[0]) if thread_row else 0
    except Exception as exc:  # noqa: BLE001 - cleanup failure is reported, never hidden
        report["errors"].append(f"{type(exc).__name__}: {exc}")
    return report


# --------------------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------------------


def money(value: float) -> str:
    """A cost with enough decimals to be honest about a fraction of a cent."""
    return f"{value:.6f}"


def cell(value: Any, limit: int = 80) -> str:
    """One markdown table cell, escaped and clipped."""
    text = str(value if value is not None else "").replace("|", "\\|").replace("\n", " ")
    text = " ".join(text.split())
    if len(text) > limit:
        text = text[: limit - 3].rstrip() + "..."
    return text


def render_report(
    *,
    results: list[IntentResult],
    specs: list[IntentSpec],
    run: RunState,
    settings: Settings,
    revision: str,
    started: dt.datetime,
    finished: dt.datetime,
    provider_probe: dict[str, Any] | None,
    cleanup: dict[str, Any] | None,
    server_log_tail: str,
    leftovers: dict[str, Any] | None = None,
) -> str:
    """Render RESULTS_LAYER2.md from this run's data only."""
    rows = [result.as_row() for result in results]
    metrics = oracles.summarize(rows)
    price = None
    price_error = ""
    try:
        price = price_for(settings.llm_provider, settings.llm_model)
    except Exception as exc:  # noqa: BLE001 - an unpriced model must not invent a cost
        price_error = str(exc)
    recomputed_cost = 0.0
    if price is not None:
        recomputed_cost = round(
            metrics["tokens_in"] / 1_000_000 * price.input_per_mtok
            + metrics["tokens_out"] / 1_000_000 * price.output_per_mtok,
            8,
        )
    expected = len(specs)
    dataset_total = len(load_intents())
    missing = [spec.intent_id for spec in specs if spec.intent_id not in {r.intent_id for r in results}]
    lines: list[str] = []
    lines.append("# Layer 2 chat evals (40 dataset intents)")
    lines.append("")
    lines.append(
        "Rebuilt by the command `python -m evals.layer2_chat_evals`. Every number below was "
        "measured by that process in this run; nothing here is hand edited."
    )
    lines.append("")
    lines.append(f"- started (UTC): {started.strftime('%Y-%m-%dT%H:%M:%SZ')}")
    lines.append(f"- finished (UTC): {finished.strftime('%Y-%m-%dT%H:%M:%SZ')}")
    lines.append(f"- git revision: {revision}")
    lines.append(f"- database: {database_name(run.database_url)}")
    lines.append(f"- provider and model: {settings.llm_provider} / {settings.llm_model}")
    lines.append(
        f"- app wiring: transport {settings.agent_tool_transport}, checkpointer "
        f"{settings.checkpointer}, chat endpoint on port {run.port}"
    )
    lines.append(
        f"- intents: {metrics['intents']} of {expected} selected completed (the dataset holds "
        f"{dataset_total})" + (f", not run: {missing}" if missing else "")
    )
    lines.append("")
    lines.append("## How the user side was scripted")
    lines.append("")
    lines.append(
        "The user is a script, never a model: while a confirmation card is parked the runner "
        "sends a bare `yes` (any longer text is classified as an edit and clears the card), a "
        "clarifying question is answered with its first option, an answered turn whose last "
        "message asks a question gets one fixed reply that accepts the first offer "
        f"(`{oracles.ENGAGE_MESSAGE}`, at most {oracles.MAX_ENGAGE_REPLIES} times per intent), "
        "and the run stops at an order, a terminal finish reason, or four user turns."
    )
    lines.append("")
    lines.append("## Metrics")
    lines.append("")
    lines.append("| metric | value |")
    lines.append("| --- | --- |")
    lines.append(f"| intents completed | {metrics['intents']} |")
    lines.append(f"| intents passed | {metrics['passed']} |")
    lines.append(f"| intents failed | {metrics['failed']} |")
    lines.append(f"| task success rate | {metrics['success_rate'] * 100:.1f}% |")
    lines.append(f"| constraint violations (failed oracles) | {metrics['violations']} |")
    lines.append(f"| orders placed | {metrics['orders_placed']} |")
    lines.append(
        f"| ordering intents that placed an order | {metrics['order_intents_placed']} of "
        f"{metrics['order_intents']} |"
    )
    lines.append(
        f"| intents that ended without an order | {metrics['no_order']} "
        "(a pass with no order is a genuine outcome for a refuse or clarify intent, and is "
        "counted here so a reader never mistakes it for a placed task) |"
    )
    ending_text = ", ".join(
        f"{name} {count}" for name, count in (metrics.get("endings") or {}).items()
    )
    lines.append(f"| how intents ended (last finish reason) | {ending_text or 'none'} |")
    lines.append(f"| average tool calls per intent | {metrics['tool_calls_mean']:.2f} |")
    lines.append(f"| average user turns per intent | {metrics['turns_mean']:.2f} |")
    lines.append(f"| answered model calls | {metrics['model_calls']} |")
    lines.append(f"| retried turns | {metrics['retries']} |")
    lines.append(f"| latency mean | {metrics['latency_mean_ms']:.0f} ms |")
    lines.append(f"| latency p50 | {metrics['latency_p50_ms']:.0f} ms |")
    lines.append(f"| latency p95 | {metrics['latency_p95_ms']:.0f} ms |")
    lines.append(f"| input tokens | {metrics['tokens_in']} |")
    lines.append(f"| output tokens | {metrics['tokens_out']} |")
    lines.append(f"| total tokens | {metrics['tokens_total']} |")
    if price is not None:
        lines.append(
            f"| total cost | ${money(recomputed_cost)} "
            f"({metrics['tokens_in']} input tokens at {price.input_per_mtok} USD per million, "
            f"{metrics['tokens_out']} output tokens at {price.output_per_mtok} USD per million) |"
        )
    else:
        lines.append(f"| total cost | not computed: {cell(price_error, 120)} |")
    lines.append("")
    lines.append("### Cost caveat")
    lines.append("")
    lines.append(
        "The price pair used above comes from `MODEL_PRICE_PER_MTOK` in `app/core/config.py` "
        f"(provider {settings.llm_provider}, model {settings.llm_model}). That pair carries the "
        "published Flash-Lite tier price forward, because the provider's pricing page listed no "
        "separate entry for this model id when the table was written on 2026-12-23. Confirm it "
        "on the provider pricing page before quoting a cost in a report or a demo."
    )
    lines.append("")
    if price is not None:
        lines.append(
            f"The app itself reported ${money(sum(result.cost_usd for result in results))} for the "
            "same turns, summed from each turn's own run.end usage (per run accounting, never the "
            "thread total, because a resumed turn restarts at the gate)."
        )
        lines.append("")
    if provider_probe:
        lines.append("## Provider limits probe")
        lines.append("")
        if provider_probe.get("probed"):
            lines.append(
                f"One {provider_probe.get('model')} request of eight output tokens: HTTP "
                f"{provider_probe.get('status')} in {provider_probe.get('elapsed_ms')} ms."
            )
            headers = provider_probe.get("limit_headers") or {}
            if headers:
                lines.append("")
                lines.append("Limit headers returned by the API:")
                lines.append("")
                for name, value in headers.items():
                    lines.append(f"- `{name}`: {cell(value, 60)}")
            else:
                lines.append("")
                lines.append(
                    "The API returned no rate limit headers, so the per project limits cannot be "
                    "measured from a response. The pacing below is what kept this run inside them."
                )
        else:
            lines.append(str(provider_probe.get("reason") or "not probed"))
        lines.append("")
    lines.append("## Oracle results")
    lines.append("")
    lines.append("| oracle | passed | failed |")
    lines.append("| --- | --- | --- |")
    tally: dict[str, list[int]] = {}
    for result in results:
        for item in result.oracles:
            counts = tally.setdefault(str(item["name"]), [0, 0])
            counts[0 if item["passed"] else 1] += 1
    for name in sorted(tally):
        passed_count, failed_count = tally[name]
        lines.append(f"| {name} | {passed_count} | {failed_count} |")
    lines.append("")
    lines.append("## Per intent results")
    lines.append("")
    lines.append(
        "| intent | profile | text | turns | ended | order | oracles | cost USD | latency ms |"
    )
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for result in results:
        profile = f"{result.profile.get('diet') or '?'}/{result.profile.get('city') or '?'}"
        verdicts = "; ".join(
            f"{'PASS' if item['passed'] else 'FAIL'} {item['name']}: {item['detail']}"
            for item in result.oracles
        )
        total_latency = sum(result.latencies_ms)
        order = f"{result.order_total_inr} INR" if result.order_placed else "none"
        ended = result.finish_reasons[-1] if result.finish_reasons else "none"
        lines.append(
            f"| {result.intent_id} | {cell(profile, 24)} | {cell(result.text, 46)} | "
            f"{result.turns} | {ended} | {order} | {cell(verdicts, 200)} | "
            f"{money(result.cost_usd)} | {total_latency} |"
        )
    skipped = [spec.intent_id for spec in specs if spec.intent_id in missing]
    if skipped:
        lines.append("")
        lines.append(
            f"Intents {skipped} were not run in this pass. The run is resumable, so running the "
            "command again with `--resume` finishes them without paying for the ones above twice."
        )
    failures = [result for result in results if not result.passed]
    lines.append("")
    lines.append("## What failed and why")
    lines.append("")
    if not failures:
        lines.append("Every completed intent passed every oracle it declares.")
    for result in failures:
        reasons = "; ".join(
            f"{item['name']}: {item['detail']}" for item in result.oracles if not item["passed"]
        )
        lines.append(f"- intent {result.intent_id} ({result.profile.get('diet')}, "
                     f"{result.profile.get('city')}): {reasons or result.status}")
        if result.error:
            lines.append(f"  - infrastructure: {result.error}")
        if result.assistant_texts:
            lines.append(f"  - last assistant text: {cell(result.assistant_texts[-1], 300)}")
        if result.tool_names:
            lines.append(f"  - tool calls: {', '.join(result.tool_names)}")
    lines.append("")
    lines.append("## Run notes")
    lines.append("")
    if run.notes:
        for note in run.notes[-40:]:
            lines.append(f"- {note}")
    elif metrics["retries"]:
        lines.append(
            f"- this report was rebuilt from the run's result files, which carry the retried "
            f"turn count ({metrics['retries']}) but not the live log lines. The metrics above "
            "count those retries honestly."
        )
    else:
        lines.append("- no retries and no rate limiting observed")
    if cleanup:
        lines.append("")
        lines.append("## Cleanup")
        lines.append("")
        lines.append(
            f"- eval users: {cleanup.get('users', 0)} row(s) deleted in the last cleanup pass "
            f"of {cleanup.get('users_submitted', 0)} tracked id(s), "
            f"{cleanup.get('users_left', 0)} left in the database"
        )
        lines.append(
            f"- checkpoint threads: {cleanup.get('sessions', 0)} row(s) deleted in the last "
            f"cleanup pass of {cleanup.get('sessions_submitted', 0)} tracked id(s), "
            f"{cleanup.get('threads_left', 0)} left in the checkpoint tables"
        )
        lines.append(
            "- a cleanup is idempotent: a second pass deletes nothing and still verifies that "
            "zero rows are left"
        )
        if leftovers:
            lines.append(
                f"- rows left in this run's window: {leftovers.get('users_left', 0)} eval user(s), "
                f"{leftovers.get('orders_left', 0)} order(s), "
                f"{leftovers.get('threads_left', 0)} checkpoint(s) for the run's session ids"
            )
            for error in leftovers.get("errors") or []:
                lines.append(f"- leftover verification error: {error}")
        lines.append(
            "- the delete statements are scoped to the users and session ids this run created, "
            "so rows from earlier manual verification in the same database are untouched"
        )
        for error in cleanup.get("errors") or []:
            lines.append(f"- cleanup error: {error}")
    if "uses fixed sampling defaults" in server_log_tail:
        lines.append("")
        lines.append(
            "Provider note: the model reports fixed sampling defaults, so the configured "
            "temperature is ignored for this model id. Route and tool choice therefore come "
            "from the model's own behaviour, which is why the oracles judge the outcome and "
            "never the wording."
        )
    if server_log_tail.strip():
        lines.append("")
        lines.append("## Server log tail")
        lines.append("")
        lines.append("```text")
        lines.extend(server_log_tail.strip().splitlines()[-20:])
        lines.append("```")
    lines.append("")
    lines.append(
        "Pacing: `--min-interval` seconds between quota bearing requests, exponential backoff on "
        "a failed turn, and one retry log line per attempt in the notes above. Provider retries "
        "inside the app are counted by the app itself and are not visible to a client, so the "
        "retry figure here counts the runner's own retries."
    )
    lines.append("")
    return "\n".join(lines)


def write_abort_report(reason: str) -> None:
    """Overwrite the report with an explicit abort, so no stale PASS can survive."""
    RESULTS_PATH.write_text(
        "\n".join(
            [
                "# Layer 2 chat evals (40 dataset intents)",
                "",
                "## ABORTED",
                "",
                reason,
                "",
                "No numbers are published from this attempt. The previous report was replaced on "
                "purpose: a stale passing report is worse than none.",
                "",
            ]
        ),
        encoding="utf-8",
    )


# --------------------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------------------


async def run(args: argparse.Namespace) -> int:
    """Run the selected intents and publish the report."""
    settings = Settings()
    if settings.database_url == settings.test_database_url:
        raise AbortRun("refusing to run: the run database is the development database")
    if not settings.gemini_api_key and settings.llm_provider == "gemini":
        raise AbortRun(
            "no GEMINI_API_KEY is configured, so a real model run would measure nothing. "
            "Add the key to backend/.env and run again."
        )
    specs = load_intents()
    if args.only:
        wanted = {int(value) for value in args.only}
        specs = [spec for spec in specs if spec.intent_id in wanted]
    if args.limit:
        specs = specs[: args.limit]
    if not specs:
        raise AbortRun("no intent matched the selection")

    revision = git_revision()
    run_key = args.run_key or utc_stamp()
    if args.resume and not args.run_key:
        candidates = (
            [path for path in RUN_ROOT.glob("*") if (path / "meta.json").exists()]
            if RUN_ROOT.exists()
            else []
        )
        if not candidates:
            raise AbortRun("--resume was given but there is no previous run directory to resume")
        # Why modification time and not the name: run keys are user chosen, so sorting them
        # by name would resume whichever sorts last alphabetically rather than the newest.
        newest = max(candidates, key=lambda path: (path / "meta.json").stat().st_mtime)
        run_key = newest.name
    state = RunState(
        run_key=run_key,
        run_dir=RUN_ROOT / run_key,
        database_url=settings.test_database_url,
        port=args.port,
    )
    state.write_meta(revision=revision, settings=settings, specs=specs)
    created_path = state.run_dir / "created.json"
    if created_path.exists():
        # Why load it back: a resumed run must not forget the ids an earlier pass created,
        # or the final cleanup would only know about the intents it ran itself.
        remembered = json.loads(created_path.read_text(encoding="utf-8"))
        state.users = [str(value) for value in remembered.get("users") or []]
        state.sessions = [str(value) for value in remembered.get("sessions") or []]
    log(f"layer 2: run key {run_key}, {len(specs)} intent(s), port {args.port}")

    started = dt.datetime.now(UTC)
    server = AppServer(
        port=args.port,
        database_url=settings.test_database_url,
        log_path=state.run_dir / "server.log",
    )
    results: list[IntentResult] = []
    provider_probe: dict[str, Any] | None = None
    cleanup: dict[str, Any] | None = None
    pacer = Pacer(args.min_interval)
    state.write_created()
    try:
        await server.start()
        log(f"layer 2: app is up on {server.base_url}")
        if args.probe_limits:
            provider_probe = await probe_provider_limits(settings)
            (state.run_dir / "provider_probe.json").write_text(
                json.dumps(provider_probe, indent=2, sort_keys=True), encoding="utf-8"
            )
            log(f"layer 2: provider probe {provider_probe.get('status')}")
        timeout = httpx.Timeout(args.turn_timeout, connect=30.0)
        async with httpx.AsyncClient(base_url=server.base_url, timeout=timeout) as client:
            for spec in specs:
                resume_path = state.result_path(spec.intent_id)
                if args.resume and resume_path.exists():
                    stored = json.loads(resume_path.read_text(encoding="utf-8"))
                    results.append(IntentResult.from_json(stored))
                    log(f"intent {spec.intent_id}: resumed from disk")
                    continue
                log(f"intent {spec.intent_id}: starting")
                result = await run_intent(
                    client=client,
                    pacer=pacer,
                    run=state,
                    spec=spec,
                    max_turns=args.max_turns,
                    turn_attempts=args.turn_attempts,
                    turn_timeout=args.turn_timeout,
                )
                results.append(result)
                resume_path.write_text(
                    json.dumps(result.as_json(), indent=2, sort_keys=True), encoding="utf-8"
                )
                state.write_created()
                verdict = "PASS" if result.passed else "FAIL"
                log(
                    f"intent {spec.intent_id}: {verdict} in {result.turns} turn(s), "
                    f"{result.tool_calls} tool call(s), {result.tokens_in + result.tokens_out} tokens"
                )
    finally:
        server.stop()
        cleanup = await cleanup_run(state.database_url, state.users, state.sessions)
        (state.run_dir / "cleanup.json").write_text(
            json.dumps(cleanup, indent=2, sort_keys=True), encoding="utf-8"
        )
        finished = dt.datetime.now(UTC)
        RESULTS_PATH.write_text(
            render_report(
                results=results,
                specs=specs,
                run=state,
                settings=settings,
                revision=revision,
                started=started,
                finished=finished,
                provider_probe=provider_probe,
                cleanup=cleanup,
                server_log_tail=server.log_tail(),
            ),
            encoding="utf-8",
        )
        log(f"layer 2: report written to {RESULTS_PATH}")

    rows = [result.as_row() for result in results]
    metrics = oracles.summarize(rows)
    log(
        f"layer 2: {metrics['passed']}/{metrics['intents']} intents passed, "
        f"{metrics['violations']} failed oracles, {metrics['tokens_total']} tokens"
    )
    if metrics["intents"] < len(specs):
        return FAILED_EXIT_CODE
    return 0 if metrics["failed"] == 0 else FAILED_EXIT_CODE


async def re_render_from_disk(run_key: str) -> int:
    """Rebuild RESULTS_LAYER2.md from a run directory, without touching the model.

    Why this exists: the report is a pure function of the measured per intent files, so a
    wording or table change must not cost another forty intents of quota. Nothing is invented:
    every number still comes from the JSON files this run wrote.
    """
    settings = Settings()
    run_dir = RUN_ROOT / run_key
    meta_path = run_dir / "meta.json"
    if not meta_path.exists():
        raise AbortRun(f"no run directory to report on: {run_dir}")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    results = [
        IntentResult.from_json(json.loads(path.read_text(encoding="utf-8")))
        for path in sorted(run_dir.glob("intent-*.json"))
    ]
    specs = [
        IntentSpec(
            intent_id=result.intent_id,
            profile=result.profile,
            text=result.text,
            expect=result.expect,
        )
        for result in results
    ]
    created_path = run_dir / "created.json"
    created = (
        json.loads(created_path.read_text(encoding="utf-8")) if created_path.exists() else {}
    )
    state = RunState(
        run_key=run_key,
        run_dir=run_dir,
        database_url=settings.test_database_url,
        port=int(meta.get("port") or DEFAULT_PORT),
    )
    state.users = [str(value) for value in created.get("users") or []]
    state.sessions = [str(value) for value in created.get("sessions") or []]
    if not state.sessions:
        # Why derive: the session id is a function of the run key and the intent id, so the
        # stored intent files are enough to rebuild the scope the cleanup must have covered.
        state.sessions = [
            f"l2-{run_key.lower()}-{intent_id:02d}"
            for intent_id in sorted(result.intent_id for result in results)
        ]
    notes_path = run_dir / "notes.json"
    if notes_path.exists():
        state.notes = [
            str(value) for value in json.loads(notes_path.read_text(encoding="utf-8"))
        ]
    log_path = run_dir / "server.log"
    server_log = log_path.read_text(encoding="utf-8", errors="replace")[-4000:] if log_path.exists() else ""
    probe_path = run_dir / "provider_probe.json"
    probe = json.loads(probe_path.read_text(encoding="utf-8")) if probe_path.exists() else None
    cleanup_path = run_dir / "cleanup.json"
    cleanup = json.loads(cleanup_path.read_text(encoding="utf-8")) if cleanup_path.exists() else None
    moments = [path.stat().st_mtime for path in run_dir.glob("*.json")]
    started = dt.datetime.fromtimestamp(min(moments), UTC) if moments else dt.datetime.now(UTC)
    finished = dt.datetime.fromtimestamp(max(moments), UTC) if moments else dt.datetime.now(UTC)
    leftovers = await verify_leftovers(
        state.database_url, state.sessions, started.timestamp()
    )
    (run_dir / "leftovers.json").write_text(
        json.dumps(leftovers, indent=2, sort_keys=True), encoding="utf-8"
    )
    RESULTS_PATH.write_text(
        render_report(
            results=results,
            specs=specs,
            run=state,
            settings=settings,
            revision=str(meta.get("git_revision") or "unavailable"),
            started=started,
            finished=finished,
            provider_probe=probe,
            cleanup=cleanup,
            server_log_tail=server_log,
            leftovers=leftovers,
        ),
        encoding="utf-8",
    )
    log(f"layer 2: report rebuilt from {len(results)} measured intent file(s) in {run_dir}")
    return 0 if all(result.passed for result in results) else FAILED_EXIT_CODE


async def probe_only(run_key: str) -> int:
    """Probe the provider once and store the answer with the run it belongs to."""
    settings = Settings()
    run_dir = RUN_ROOT / run_key
    if not run_dir.exists():
        log(f"ABORTED: no run directory {run_dir} to attach the probe to")
        return ABORT_EXIT_CODE
    probe = await probe_provider_limits(settings)
    (run_dir / "provider_probe.json").write_text(
        json.dumps(probe, indent=2, sort_keys=True), encoding="utf-8"
    )
    log(f"probe for {run_key}: HTTP {probe.get('status') or probe.get('reason')}")
    return 0


async def cleanup_only(run_key: str) -> int:
    """Delete the rows a previous run left behind, read from its created.json.

    Why this exists: an interrupted or failed run loses its in-memory list, so the ids are
    kept on disk and can be removed later without touching anyone else's rows.
    """
    settings = Settings()
    run_dir = RUN_ROOT / run_key
    created_path = run_dir / "created.json"
    if not created_path.exists():
        log(f"ABORTED: no created.json for run {run_key!r} in {run_dir}")
        return ABORT_EXIT_CODE
    payload = json.loads(created_path.read_text(encoding="utf-8"))
    users = [str(value) for value in payload.get("users") or []]
    sessions = [str(value) for value in payload.get("sessions") or []]
    report = await cleanup_run(settings.test_database_url, users, sessions)
    (run_dir / "cleanup.json").write_text(
        json.dumps(report, indent=2, sort_keys=True), encoding="utf-8"
    )
    log(
        f"cleanup for {run_key}: {report.get('users', 0)} user(s) and "
        f"{report.get('sessions', 0)} thread(s) deleted, rows left {report.get('users_left', 0)}"
    )
    for error in report.get("errors") or []:
        log(f"cleanup error: {error}")
    return 0 if not (report.get("errors") or report.get("users_left")) else FAILED_EXIT_CODE


def build_parser() -> argparse.ArgumentParser:
    """The command line: small verification runs, resuming, and honest pacing control."""
    parser = argparse.ArgumentParser(description="Layer 2 chat evals over the dataset intents")
    parser.add_argument("--limit", type=int, default=0, help="run only the first N intents")
    parser.add_argument("--only", nargs="*", default=[], help="run only these intent ids")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="port for the app under test")
    parser.add_argument(
        "--min-interval",
        type=float,
        default=DEFAULT_MIN_INTERVAL_SECONDS,
        help="seconds to wait between quota bearing requests",
    )
    parser.add_argument("--max-turns", type=int, default=oracles.MAX_USER_TURNS)
    parser.add_argument("--turn-attempts", type=int, default=DEFAULT_TURN_ATTEMPTS)
    parser.add_argument("--turn-timeout", type=float, default=DEFAULT_TURN_TIMEOUT_SECONDS)
    parser.add_argument("--run-key", default=None, help="name for this run directory")
    parser.add_argument(
        "--resume",
        action="store_true",
        help="continue the newest run directory instead of starting a new one",
    )
    parser.add_argument(
        "--report",
        default=None,
        metavar="RUN_KEY",
        help="rebuild the report from a run directory, without calling the model",
    )
    parser.add_argument(
        "--cleanup",
        default=None,
        metavar="RUN_KEY",
        help="delete the rows a previous run directory created, then exit",
    )
    parser.add_argument(
        "--probe-only",
        default=None,
        metavar="RUN_KEY",
        help="probe the provider limits once and store the answer with a run, then exit",
    )
    parser.add_argument(
        "--probe-limits",
        action="store_true",
        help="make one tiny provider request and record what it says about limits",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the evals, and never leave a stale report behind."""
    args = build_parser().parse_args(argv)
    try:
        if args.report:
            return asyncio.run(re_render_from_disk(args.report))
        if args.probe_only:
            return asyncio.run(probe_only(args.probe_only))
        if args.cleanup:
            return asyncio.run(cleanup_only(args.cleanup))
        return asyncio.run(run(args))
    except AbortRun as exc:
        write_abort_report(str(exc))
        log(f"ABORTED: {exc}")
        return ABORT_EXIT_CODE
    except KeyboardInterrupt:
        write_abort_report("the run was interrupted before it could finish")
        return ABORT_EXIT_CODE
    except Exception as exc:  # noqa: BLE001 - an unexpected failure still rewrites the report
        write_abort_report(f"the run failed unexpectedly: {type(exc).__name__}: {exc}")
        log(f"ABORTED: {type(exc).__name__}: {exc}")
        return ABORT_EXIT_CODE


if __name__ == "__main__":
    raise SystemExit(main())
