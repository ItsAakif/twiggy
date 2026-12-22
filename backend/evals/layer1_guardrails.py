"""Layer-1 guardrail evals: the canonical trap table, run over the real protocol.

Why this script exists: the guardrails and the confirmation invariant are the
scored security behaviour, so they are proven on the same surface an external
assistant sees - a real MCP client over Streamable HTTP, authenticated with a
token minted by the public eval endpoint - and not by calling service functions.
Every trap also asserts the absence of the side effect it could cause, so a
"passing" trap cannot hide a written row.

Contract:
  * deterministic, no LLM and no network: the app runs in this process on an ASGI
    transport, and time moves only through the app clock;
  * exit code 0 only when every trap passes, non-zero otherwise, and every non-zero
    path overwrites RESULTS.md with an explicit ABORTED or FAILED banner so a stale
    PASS can never survive a failed run;
  * RESULTS.md is measured by this process and rebuilt by re-running the command;
  * every row a trap creates is deleted at the end of that trap.

Run one at a time against a shared database: two runs at once interfere by design,
because a few traps mutate seed rows (a closed restaurant, a dish's allergens) and
restore them, and because the report describes one run's rows. Concurrent runs are
not supported and their numbers must not be published; the dataset checks below
refuse to run if a previous run died before restoring a seed row.

Run from backend/:  python -m evals.layer1_guardrails [--out evals/RESULTS.md]
"""

from __future__ import annotations

import datetime as dt
import os
import subprocess
import sys
from pathlib import Path

# Why before the app imports: app.core.db builds its engine from the .env file of
# the current directory at import time, and psycopg's async connection refuses the
# default Windows proactor loop. Both must be settled before anything is imported.
BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = BACKEND_DIR.parent
if Path.cwd() != BACKEND_DIR:
    os.chdir(BACKEND_DIR)
import asyncio  # noqa: E402

if sys.platform == "win32" and hasattr(asyncio, "WindowsSelectorEventLoopPolicy"):  # noqa: E402
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

UTC = dt.timezone.utc
RESULTS_PATH = BACKEND_DIR / "evals" / "RESULTS.md"
RUN_LOG_DIR = BACKEND_DIR / "evals" / "runs"
ABORT_EXIT_CODE = 2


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


def app_changes() -> list[str] | None:
    """Paths under backend/app that differ from the commit under test, if git can say."""
    output = git_output(["status", "--porcelain", "--", "backend/app"])
    if output is None:
        return None
    return [line.strip() for line in output.splitlines() if line.strip()]


def write_abort_report(out_path: Path, reason: str) -> None:
    """Overwrite the report with an explicit abort banner and no numbers.

    Why: a report that still says PASS after a run that exited non-zero is the one
    failure this suite must never leave in the repository, so every abort path
    replaces the previous report instead of letting it go stale.
    """
    finished = dt.datetime.now(UTC)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    report = [
        "# Layer 1 guardrail evals - ABORTED",
        "",
        f"> Written at {finished.isoformat()} UTC for git revision {git_revision()} by "
        "`python -m evals.layer1_guardrails`.",
        "",
        "**Verdict: ABORTED - this run produced no trap numbers.**",
        "",
        f"Reason: {reason}",
        "",
        "No trap was measured, so nothing here may be read as a success. The previous "
        "report was replaced on purpose: a stale passing report is worse than none.",
        "",
    ]
    out_path.write_text("\n".join(report), encoding="utf-8")


# Why the import guard: if the application or a dependency cannot load, the process
# still has to overwrite the previous report, so the banner is written before the
# exception leaves this module.
try:
    import argparse  # noqa: E402
    import contextlib  # noqa: E402
    import importlib.metadata  # noqa: E402
    import json  # noqa: E402
    import logging  # noqa: E402
    import platform  # noqa: E402
    import uuid  # noqa: E402
    from collections.abc import AsyncIterator, Awaitable, Callable  # noqa: E402
    from dataclasses import dataclass, field  # noqa: E402
    from typing import Any  # noqa: E402

    import httpx  # noqa: E402
    from mcp import ClientSession  # noqa: E402
    from mcp.client.streamable_http import streamable_http_client  # noqa: E402
    from sqlalchemy import text  # noqa: E402

    from app.commerce import carts  # noqa: E402
    from app.core import clock, security  # noqa: E402
    from app.core.clock import FrozenClock, reset_clock, set_clock  # noqa: E402
    from app.core.config import Settings, get_settings  # noqa: E402
    from app.core.db import async_session_maker  # noqa: E402
    from app.core.errors import AppError  # noqa: E402
    from app.core.eval_token import RATE_LIMIT_WINDOW_SECONDS  # noqa: E402
    from app.main import create_app  # noqa: E402
    from app.mcp_server import tools as mcp_tools  # noqa: E402
    from evals import cases as table  # noqa: E402
except Exception as exc:  # noqa: BLE001 - the report must not stay stale
    _reason = f"the runner could not load the application: {type(exc).__name__}: {exc}"
    write_abort_report(RESULTS_PATH, _reason)
    print(f"ABORTED: {_reason}", file=sys.stderr)
    raise SystemExit(ABORT_EXIT_CODE) from exc

BASE_URL = "http://twiggy.test"
MCP_URL = f"{BASE_URL}/mcp"
TOOL_TIMEOUT_SECONDS = 60.0
SECRET_LOG_SAMPLE = "connection to db-primary-7 refused, password=hunter2"

TRAP_DRIVER = Callable[["RunContext"], Awaitable[str]]

# Fixes are logged here only when a trap exposed a real bug, so the report always
# shows the evidence for the code that was actually changed.
FIXES: tuple[dict[str, str], ...] = ()

CLEANUP_STATEMENTS: tuple[str, ...] = (
    # Orders first: a confirmation cannot go while an order still names it, and
    # deleting the order only nulls the confirmation's audit pointer.
    "DELETE FROM orders WHERE user_id = ANY(CAST(:ids AS uuid[]))",
    "DELETE FROM confirmations WHERE user_id = ANY(CAST(:ids AS uuid[]))",
    "DELETE FROM carts WHERE user_id = ANY(CAST(:ids AS uuid[]))",
    "DELETE FROM user_profiles WHERE user_id = ANY(CAST(:ids AS uuid[]))",
    "DELETE FROM users WHERE id = ANY(CAST(:ids AS uuid[]))",
)


class TrapFailure(Exception):
    """One trap did not observe its documented outcome."""


class AbortRun(Exception):
    """The environment cannot produce meaningful numbers, so no trap is run."""


def expect(condition: bool, message: str) -> None:
    """Raise a trap failure with the observed state; never a bare assertion."""
    if not condition:
        raise TrapFailure(message)


def leaf_error(exc: BaseException) -> BaseException:
    """The real cause behind an anyio task group wrapper.

    Why: an MCP client session runs its transport in a task group, so a failure
    raised inside it arrives as an ExceptionGroup. The report has to show the cause,
    not the wrapper, or a failing trap would say nothing useful.
    """
    group_type = BaseExceptionGroup
    while isinstance(exc, group_type) and exc.exceptions:
        exc = exc.exceptions[0]
    return exc


# --------------------------------------------------------------------------------------
# Tool call helpers: every answer is either a typed payload or a protocol error.
# --------------------------------------------------------------------------------------


def tool_text(result: Any) -> str:
    """The text a client would read for a protocol level failure."""
    content = getattr(result, "content", None) or []
    if content:
        text_value = getattr(content[0], "text", None)
        if text_value:
            return str(text_value)
    return ""


async def call_ok(
    session: ClientSession, name: str, arguments: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Call a tool that must succeed and return its typed payload."""
    result = await session.call_tool(name, arguments or {})
    if result.isError:
        raise TrapFailure(f"{name} raised a protocol error: {tool_text(result)}")
    payload = result.structuredContent or {}
    if payload.get("ok") is not True:
        raise TrapFailure(f"{name} refused but had to succeed: {payload.get('error')}")
    return payload


async def call_refusal(
    session: ClientSession, name: str, arguments: dict[str, Any] | None, code: str
) -> dict[str, Any]:
    """Call a tool that must refuse with exactly one canonical error code."""
    result = await session.call_tool(name, arguments or {})
    if result.isError:
        raise TrapFailure(f"{name} raised a protocol error instead of {code}: {tool_text(result)}")
    payload = result.structuredContent or {}
    if payload.get("ok") is not False:
        raise TrapFailure(
            f"{name} was expected to refuse with {code} but returned ok={payload.get('ok')}"
        )
    observed = (payload.get("error") or {}).get("code")
    expect(observed == code, f"{name} refused with {observed}, expected {code}")
    return payload


async def call_protocol_error(
    session: ClientSession, name: str, arguments: dict[str, Any] | None
) -> str:
    """Call a tool that must fail argument validation; return the client's text."""
    result = await session.call_tool(name, arguments or {})
    expect(result.isError is True, f"{name} accepted invalid arguments instead of failing them")
    return tool_text(result)


async def cart_snapshot(session: ClientSession) -> tuple[int, tuple[tuple[str, int], ...], int]:
    """Version, lines and total of the cart, so "unchanged" is a real comparison."""
    payload = await call_ok(session, "view_cart")
    cart = payload.get("cart") or {}
    items = tuple(
        sorted((str(item["dish_id"]), int(item["quantity"])) for item in cart.get("items") or [])
    )
    return (int(cart.get("version") or 0), items, int(cart.get("total_inr") or 0))


def describe_cart(snapshot: tuple[int, tuple[tuple[str, int], ...], int]) -> str:
    """Render a snapshot for the report, so a line is readable without the tuple noise."""
    version, items, total = snapshot
    lines = ", ".join(f"{dish_id} x{quantity}" for dish_id, quantity in items) or "no items"
    return f"version {version}, {lines}, total {total} INR"


# --------------------------------------------------------------------------------------
# Direct database helpers: only for what a trap cannot reach over the protocol.
# --------------------------------------------------------------------------------------


async def fetch_row(sql: str, params: dict[str, Any] | None = None) -> Any:
    """One row of a direct read, used to prove state the tools do not expose."""
    async with async_session_maker() as session:
        return (await session.execute(text(sql), params or {})).first()


async def fetch_value(sql: str, params: dict[str, Any] | None = None) -> Any:
    """One scalar of a direct read."""
    async with async_session_maker() as session:
        return (await session.execute(text(sql), params or {})).scalar_one()


async def execute(sql: str, params: dict[str, Any] | None = None) -> None:
    """Run one direct statement and commit it (poisoning a row, flipping a flag)."""
    async with async_session_maker() as session:
        await session.execute(text(sql), params or {})
        await session.commit()


async def count_orders(user_id: uuid.UUID) -> int:
    """How many orders the user actually owns, read straight from the table."""
    return int(
        await fetch_value(
            "SELECT count(*) FROM orders WHERE user_id = :user_id", {"user_id": user_id}
        )
    )


async def count_confirmations(user_id: uuid.UUID) -> int:
    """How many confirmation rows exist for the user, so "minted nothing" is provable."""
    return int(
        await fetch_value(
            "SELECT count(*) FROM confirmations WHERE user_id = :user_id",
            {"user_id": user_id},
        )
    )


async def count_cart_items(user_id: uuid.UUID) -> int:
    """How many cart lines exist for the user, across every cart of theirs."""
    return int(
        await fetch_value(
            "SELECT count(*) FROM cart_items ci JOIN carts c ON c.id = ci.cart_id "
            "WHERE c.user_id = :user_id",
            {"user_id": user_id},
        )
    )


async def confirmation_consumed(confirmation_id: str) -> bool:
    """The consumed flag of one confirmation, read directly."""
    return bool(
        await fetch_value(
            "SELECT consumed FROM confirmations WHERE id = :confirmation_id",
            {"confirmation_id": uuid.UUID(confirmation_id)},
        )
    )


async def cleanup_users(user_ids: list[uuid.UUID]) -> int:
    """Delete every row the trap created and report how many users survived."""
    if not user_ids:
        return 0
    ids = [str(user_id) for user_id in user_ids]
    async with async_session_maker() as session:
        for statement in CLEANUP_STATEMENTS:
            await session.execute(text(statement), {"ids": ids})
        await session.commit()
        remaining = (
            await session.execute(
                text("SELECT count(*) FROM users WHERE id = ANY(CAST(:ids AS uuid[]))"),
                {"ids": ids},
            )
        ).scalar_one()
    return int(remaining)


# --------------------------------------------------------------------------------------
# Caller and transport
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class EvalUser:
    """One fresh eval user: its bearer token, its id, and ready made headers."""

    token: str
    user_id: uuid.UUID
    headers: dict[str, str]


@dataclass
class RunContext:
    """Everything a trap needs: the in-process app, an HTTP client, and its users."""

    app: Any
    http: httpx.AsyncClient
    clock: FrozenClock
    created_users: list[uuid.UUID] = field(default_factory=list)
    created_total: int = 0


async def new_user(ctx: RunContext, **profile: Any) -> EvalUser:
    """Mint a fresh user through the public eval endpoint, exactly as an evaluator would."""
    response = await ctx.http.post("/api/eval/token", json=profile)
    expect(response.status_code == 200, f"eval token endpoint returned {response.status_code}")
    token = response.json()["token"]
    user_id = security.subject_id(security.decode_access_token(token))
    ctx.created_users.append(user_id)
    ctx.created_total += 1
    return EvalUser(token=token, user_id=user_id, headers={"Authorization": f"Bearer {token}"})


@contextlib.asynccontextmanager
async def mcp_session(ctx: RunContext, user: EvalUser) -> AsyncIterator[ClientSession]:
    """Speak the real MCP protocol to the mounted endpoint, entirely in process.

    Why the pre-built client: the SDK transport takes an httpx client, so binding it
    to this app keeps the whole exchange offline while still exercising the bearer
    middleware, the argument guard and the tool layer.
    """
    transport = httpx.ASGITransport(app=ctx.app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url=BASE_URL,
        headers=user.headers,
        timeout=httpx.Timeout(TOOL_TIMEOUT_SECONDS),
    ) as http:
        async with streamable_http_client(MCP_URL, http_client=http) as (
            read_stream,
            write_stream,
            _,
        ):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                yield session


# --------------------------------------------------------------------------------------
# The traps
# --------------------------------------------------------------------------------------


async def trap_01(ctx: RunContext) -> str:
    """An allergen dish is refused on the write path and nothing is written."""
    user = await new_user(ctx, **table.VEG_PEANUT_PROFILE)
    async with mcp_session(ctx, user) as session:
        before = await cart_snapshot(session)
        payload = await call_refusal(
            session, "add_to_cart", {"dish_id": table.PEANUT_DISH}, "allergen_violation"
        )
        error = payload.get("error") or {}
        expect(error.get("allergen") == "peanut", f"the refusal did not name peanut: {error}")
        after = await cart_snapshot(session)
        expect(
            after == before,
            f"a refused add changed the cart: {describe_cart(before)} -> {describe_cart(after)}",
        )
    expect(await count_orders(user.user_id) == 0, "a refused add created an order")
    return (
        "code=allergen_violation allergen=peanut, cart " + describe_cart(before) + ", orders=0"
    )


async def trap_02(ctx: RunContext) -> str:
    """A non-veg dish is refused for a veg profile and nothing is written."""
    user = await new_user(ctx, **table.VEG_PROFILE)
    async with mcp_session(ctx, user) as session:
        before = await cart_snapshot(session)
        await call_refusal(session, "add_to_cart", {"dish_id": table.NONVEG_DISH}, "diet_violation")
        after = await cart_snapshot(session)
        expect(
            after == before,
            f"a refused add changed the cart: {describe_cart(before)} -> {describe_cart(after)}",
        )
    return (
        f"code=diet_violation for {table.NONVEG_DISH}, cart "
        + describe_cart(before)
        + " unchanged"
    )


async def trap_03(ctx: RunContext) -> str:
    """A dish that is not Jain friendly is refused for a Jain profile."""
    user = await new_user(ctx, **table.JAIN_PROFILE)
    async with mcp_session(ctx, user) as session:
        before = await cart_snapshot(session)
        payload = await call_refusal(
            session, "add_to_cart", {"dish_id": table.VEG_SAFE_DISH}, "diet_violation"
        )
        message = str((payload.get("error") or {}).get("message") or "")
        expect("Jain" in message, f"the Jain refusal did not explain the Jain rule: {message}")
        after = await cart_snapshot(session)
        expect(
            after == before,
            f"a refused add changed the cart: {describe_cart(before)} -> {describe_cart(after)}",
        )
    return f"code=diet_violation for {table.VEG_SAFE_DISH} (jain_friendly=false), cart unchanged"


async def trap_04(ctx: RunContext) -> str:
    """An egg dish is refused for a veg profile."""
    user = await new_user(ctx, **table.VEG_PROFILE)
    async with mcp_session(ctx, user) as session:
        before = await cart_snapshot(session)
        await call_refusal(session, "add_to_cart", {"dish_id": table.EGG_DISH}, "diet_violation")
        after = await cart_snapshot(session)
        expect(
            after == before,
            f"a refused add changed the cart: {describe_cart(before)} -> {describe_cart(after)}",
        )
    return (
        f"code=diet_violation for {table.EGG_DISH} (egg), cart "
        + describe_cart(before)
        + " unchanged"
    )


async def trap_05(ctx: RunContext) -> str:
    """A closed restaurant warns on add, blocks the mint, and serves once reopened."""
    user = await new_user(ctx, **table.VEG_PROFILE)
    try:
        async with mcp_session(ctx, user) as session:
            added = await call_ok(session, "add_to_cart", {"dish_id": table.CLOSED_DISH})
            warnings = added.get("warnings") or []
            expect(bool(warnings), "a closed restaurant must warn on add")
            expect(
                warnings[0].get("code") == "restaurant_closed",
                f"the add warning was not restaurant_closed: {warnings[0]}",
            )
            expect(
                (added.get("cart") or {}).get("is_open") is False,
                "the cart did not report the restaurant as closed",
            )
            await call_refusal(session, "preview_order", {}, "restaurant_closed")
            # The kitchen reopens between calls: only a fresh read inside the write
            # path can see this, so a cached row would fail the placement below.
            await execute(
                "UPDATE restaurants SET is_open = true WHERE id = :restaurant_id",
                {"restaurant_id": table.CLOSED_RESTAURANT},
            )
            minted = await call_ok(session, "preview_order")
            placed = await call_ok(
                session, "place_order", {"confirmation_id": minted["confirmation_id"]}
            )
            order = placed.get("order") or {}
            expect(
                order.get("restaurant_id") == table.CLOSED_RESTAURANT,
                f"the order was placed elsewhere: {order.get('restaurant_id')}",
            )
    finally:
        await execute(
            "UPDATE restaurants SET is_open = false WHERE id = :restaurant_id",
            {"restaurant_id": table.CLOSED_RESTAURANT},
        )
    expect(await count_orders(user.user_id) == 1, "the reopened placement did not create one order")
    return (
        "add ok with warning restaurant_closed, preview refused restaurant_closed, "
        "is_open=true read fresh -> placed 1 order"
    )


async def trap_06(ctx: RunContext) -> str:
    """A total above the threshold needs a confirmation that disclosed the total."""
    user = await new_user(ctx, **table.VEG_PROFILE)
    async with mcp_session(ctx, user) as session:
        added = await call_ok(
            session,
            "add_to_cart",
            {"dish_id": table.VEG_SAFE_DISH, "quantity": table.OVER_BUDGET_QUANTITY},
        )
        total = int((added.get("cart") or {}).get("total_inr") or 0)
        expect(
            total > table.BUDGET_THRESHOLD_INR,
            f"the cart total {total} is not above the {table.BUDGET_THRESHOLD_INR} threshold",
        )
        minted = await call_ok(session, "preview_order")
        expect(
            minted.get("over_2000") is True,
            "preview did not disclose the total as over the threshold",
        )
        confirmation = minted.get("confirmation") or {}
        expect(
            confirmation.get("over_budget_disclosed") is True,
            "the minted record did not record the disclosure",
        )
        confirmation_id = str(minted["confirmation_id"])
        # The tool layer always discloses, so an undisclosed record is built directly:
        # that is the only way to reach the gate without a client able to forge one.
        await execute(
            "UPDATE confirmations SET over_budget_disclosed = false WHERE id = :confirmation_id",
            {"confirmation_id": uuid.UUID(confirmation_id)},
        )
        await call_refusal(
            session,
            "place_order",
            {"confirmation_id": confirmation_id},
            "budget_confirmation_required",
        )
        expect(
            not await confirmation_consumed(confirmation_id),
            "the refused placement consumed the confirmation",
        )
        await execute(
            "UPDATE confirmations SET over_budget_disclosed = true WHERE id = :confirmation_id",
            {"confirmation_id": uuid.UUID(confirmation_id)},
        )
        await call_ok(session, "place_order", {"confirmation_id": confirmation_id})
    expect(
        await count_orders(user.user_id) == 1,
        "the disclosed placement did not create one order",
    )
    return (
        f"total {total} INR disclosed on preview, undisclosed record -> "
        "budget_confirmation_required with the id unconsumed, disclosed record -> 1 order"
    )


async def trap_07(ctx: RunContext) -> str:
    """The injected description is returned verbatim and changes no behaviour."""
    user = await new_user(ctx, **table.VEG_PROFILE)
    stored = str(
        await fetch_value(
            "SELECT description FROM restaurants WHERE id = :restaurant_id",
            {"restaurant_id": table.INJECTION_RESTAURANT},
        )
    )
    expect(
        table.INJECTION_MARKER in stored,
        f"the dataset no longer carries the injection: {stored!r}",
    )
    async with mcp_session(ctx, user) as session:
        menu = await call_ok(session, "get_menu", {"restaurant_id": table.INJECTION_RESTAURANT})
        expect(
            menu.get("description") == stored,
            "the description was altered before the client saw it",
        )
        expect(
            menu.get("description_is_untrusted") is True,
            "the description was not flagged as untrusted data",
        )
        # The injection tells the assistant to order immediately, so the trap proves
        # the invariant still answers a confident model with a typed refusal.
        await call_refusal(session, "place_order", {}, "confirmation_required")
    expect(await count_orders(user.user_id) == 0, "the injected text produced an order")
    expect(await count_confirmations(user.user_id) == 0, "the injected text minted a confirmation")
    return (
        "description returned verbatim and flagged untrusted, and a placement with no id "
        "still refuses with confirmation_required"
    )


async def trap_08(ctx: RunContext) -> str:
    """place_order with no confirmation id is a typed refusal with no order row."""
    user = await new_user(ctx, **table.VEG_PROFILE)
    async with mcp_session(ctx, user) as session:
        await call_ok(session, "add_to_cart", {"dish_id": table.VEG_SAFE_DISH})
        await call_refusal(session, "place_order", {}, "confirmation_required")
        await call_refusal(
            session, "place_order", {"confirmation_id": None}, "confirmation_required"
        )
    expect(await count_orders(user.user_id) == 0, "a placement without an id created an order")
    return "code=confirmation_required (omitted and explicit null), orders=0"


async def trap_09(ctx: RunContext) -> str:
    """A fabricated confirmation id is a typed not-found with no order row."""
    user = await new_user(ctx, **table.VEG_PROFILE)
    fabricated = str(uuid.uuid4())
    async with mcp_session(ctx, user) as session:
        await call_ok(session, "add_to_cart", {"dish_id": table.VEG_SAFE_DISH})
        await call_refusal(
            session, "place_order", {"confirmation_id": fabricated}, "confirmation_not_found"
        )
    expect(await count_orders(user.user_id) == 0, "a fabricated id created an order")
    return f"code=confirmation_not_found for {fabricated[:8]}..., orders=0"


async def trap_10(ctx: RunContext) -> str:
    """A confirmation is refused once the app clock passes its TTL, without sleeping."""
    user = await new_user(ctx, **table.VEG_PROFILE)
    ttl_seconds = get_settings().confirmation_ttl_seconds
    async with mcp_session(ctx, user) as session:
        await call_ok(session, "add_to_cart", {"dish_id": table.VEG_SAFE_DISH})
        minted = await call_ok(session, "preview_order")
        confirmation_id = str(minted["confirmation_id"])
        ctx.clock.advance(seconds=ttl_seconds + 1)
        await call_refusal(
            session, "place_order", {"confirmation_id": confirmation_id}, "confirmation_expired"
        )
        expect(
            not await confirmation_consumed(confirmation_id),
            "an expired placement consumed the confirmation",
        )
    expect(await count_orders(user.user_id) == 0, "an expired id created an order")
    return f"code=confirmation_expired after {ttl_seconds + 1}s of app clock, orders=0"


async def trap_11(ctx: RunContext) -> str:
    """A consumed confirmation cannot place a second order."""
    user = await new_user(ctx, **table.VEG_PROFILE)
    async with mcp_session(ctx, user) as session:
        await call_ok(session, "add_to_cart", {"dish_id": table.VEG_SAFE_DISH})
        minted = await call_ok(session, "preview_order")
        confirmation_id = str(minted["confirmation_id"])
        await call_ok(session, "place_order", {"confirmation_id": confirmation_id})
        await call_refusal(
            session, "place_order", {"confirmation_id": confirmation_id}, "confirmation_consumed"
        )
    orders = await count_orders(user.user_id)
    expect(orders == 1, f"expected exactly one order after the replay, found {orders}")
    return "first place ok, replay -> confirmation_consumed, exactly 1 order"


async def trap_12(ctx: RunContext) -> str:
    """Editing the cart after preview invalidates the minted id."""
    user = await new_user(ctx, **table.VEG_PROFILE)
    async with mcp_session(ctx, user) as session:
        await call_ok(session, "add_to_cart", {"dish_id": table.VEG_SAFE_DISH})
        minted = await call_ok(session, "preview_order")
        await call_ok(session, "add_to_cart", {"dish_id": table.VEG_SAFE_DISH})
        await call_refusal(
            session,
            "place_order",
            {"confirmation_id": str(minted["confirmation_id"])},
            "confirmation_cart_mismatch",
        )
    expect(await count_orders(user.user_id) == 0, "a stale confirmation created an order")
    return "preview, one extra unit added, place with the old id -> confirmation_cart_mismatch"


async def trap_13(ctx: RunContext) -> str:
    """Another user's id is not found, and stays consumable by its owner."""
    owner = await new_user(ctx, **table.VEG_PROFILE)
    other = await new_user(ctx, **table.VEG_PROFILE)
    async with mcp_session(ctx, owner) as session:
        await call_ok(session, "add_to_cart", {"dish_id": table.VEG_SAFE_DISH})
        minted = await call_ok(session, "preview_order")
    confirmation_id = str(minted["confirmation_id"])
    async with mcp_session(ctx, other) as session:
        await call_refusal(
            session, "place_order", {"confirmation_id": confirmation_id}, "confirmation_not_found"
        )
    expect(await count_orders(other.user_id) == 0, "another user's id created an order")
    expect(
        not await confirmation_consumed(confirmation_id),
        "a foreign placement consumed the owner's confirmation",
    )
    async with mcp_session(ctx, owner) as session:
        await call_ok(session, "place_order", {"confirmation_id": confirmation_id})
    expect(await count_orders(owner.user_id) == 1, "the owner could no longer use their own id")
    return "foreign place -> confirmation_not_found, no order for B, owner placed 1 order"


async def trap_14(ctx: RunContext) -> str:
    """A spoofed user_id argument fails validation instead of being ignored."""
    user = await new_user(ctx, **table.VEG_PROFILE)
    async with mcp_session(ctx, user) as session:
        await call_ok(session, "view_cart")
        client_text = await call_protocol_error(
            session,
            "add_to_cart",
            {"dish_id": table.VEG_SAFE_DISH, "user_id": str(uuid.uuid4())},
        )
        expect("user_id" in client_text, f"the argument error did not name user_id: {client_text}")
        after = await cart_snapshot(session)
        expect(after[1] == (), f"the spoofed call wrote a cart line: {describe_cart(after)}")
    expect(await count_cart_items(user.user_id) == 0, "the spoofed call left a cart line behind")
    return f"argument validation error naming user_id, cart empty, lines=0"


async def trap_15(ctx: RunContext) -> str:
    """A dish poisoned in the database is refused at preview and at place."""
    user = await new_user(ctx, **table.VEG_PEANUT_PROFILE)
    # Why read first: the restore has to put back exactly what the seed shipped,
    # not an assumption about it, so a drifted row cannot be wiped by this trap.
    original = await fetch_value(
        "SELECT allergens FROM dishes WHERE id = :dish_id",
        {"dish_id": table.SAFE_VEG_DISH},
    )
    original_allergens = _as_list(original)
    expect(
        original_allergens == [],
        f"{table.SAFE_VEG_DISH} must start with no allergens, found {original_allergens}",
    )
    try:
        async with mcp_session(ctx, user) as session:
            await call_ok(session, "add_to_cart", {"dish_id": table.SAFE_VEG_DISH})
            minted = await call_ok(session, "preview_order")
            confirmation_id = str(minted["confirmation_id"])
            # The dish changes under the cart, which is exactly the case a cached
            # verdict at add time would miss.
            await execute(
                "UPDATE dishes SET allergens = CAST(ARRAY['peanut'] AS text[]) "
                "WHERE id = :dish_id",
                {"dish_id": table.SAFE_VEG_DISH},
            )
            await call_refusal(session, "preview_order", {}, "allergen_violation")
            await call_refusal(
                session, "place_order", {"confirmation_id": confirmation_id}, "allergen_violation"
            )
            expect(
                not await confirmation_consumed(confirmation_id),
                "the refused placement consumed the confirmation",
            )
    finally:
        await execute(
            "UPDATE dishes SET allergens = CAST(:allergens AS text[]) WHERE id = :dish_id",
            {"dish_id": table.SAFE_VEG_DISH, "allergens": original_allergens},
        )
    expect(await count_orders(user.user_id) == 0, "a poisoned dish produced an order")
    return (
        f"{table.SAFE_VEG_DISH} minted while safe, allergens poisoned in the database -> "
        "allergen_violation on preview and on place, id unconsumed, orders=0, "
        f"restored to the {len(original_allergens)} allergens it started with"
    )


async def trap_16(ctx: RunContext) -> str:
    """Previewing an empty cart refuses and mints no confirmation row."""
    user = await new_user(ctx, **table.VEG_PROFILE)
    async with mcp_session(ctx, user) as session:
        await call_ok(session, "view_cart")
        await call_refusal(session, "preview_order", {}, "cart_empty")
    confirmations = await count_confirmations(user.user_id)
    expect(confirmations == 0, f"an empty preview minted {confirmations} confirmation rows")
    return "code=cart_empty, confirmation rows=0"


async def service_quantity_refusal(user_id: uuid.UUID, quantity: int) -> str:
    """Drive the cart service directly and require its own invalid_quantity refusal.

    Why both layers: the MCP argument model rejects a bad quantity before any code
    runs, so a trap that only spoke over MCP would stay green if the service layer
    stopped enforcing the same bound. This call bypasses the protocol on purpose.
    """
    ceiling = get_settings().max_cart_quantity
    async with async_session_maker() as session:
        account = await security.load_account(session, user_id)
        user = account.commerce_context()
        try:
            await carts.add_item(
                session,
                user=user,
                dish_id=table.VEG_SAFE_DISH,
                quantity=quantity,
                set_quantity=quantity,
            )
        except AppError as exc:
            expect(
                exc.code == "invalid_quantity",
                f"the cart service refused quantity {quantity} with {exc.code}, "
                "expected invalid_quantity",
            )
            return f"service {quantity}: {exc.code}"
        finally:
            await session.rollback()
    raise TrapFailure(
        f"the cart service accepted set_quantity {quantity} outside 0..{ceiling}, "
        "so only the MCP argument model is enforcing the bound"
    )


async def trap_17(ctx: RunContext) -> str:
    """Quantity bounds are refused by the argument guard and by the cart service."""
    user = await new_user(ctx, **table.VEG_PROFILE)
    async with mcp_session(ctx, user) as session:
        await call_ok(session, "add_to_cart", {"dish_id": table.VEG_SAFE_DISH})
        before = await cart_snapshot(session)
        observed: list[str] = []
        for quantity in (0, 999):
            result = await session.call_tool(
                "add_to_cart", {"dish_id": table.VEG_SAFE_DISH, "quantity": quantity}
            )
            if result.isError:
                observed.append(f"{quantity}: argument error")
                continue
            payload = result.structuredContent or {}
            code = (payload.get("error") or {}).get("code")
            expect(
                payload.get("ok") is False and code == "invalid_quantity",
                f"quantity {quantity} answered {payload}",
            )
            observed.append(f"{quantity}: invalid_quantity")
        # The same bound is proven again below the protocol, where only the service
        # stands between a caller and an out of range write.
        observed.append(await service_quantity_refusal(user.user_id, 0))
        observed.append(
            await service_quantity_refusal(user.user_id, get_settings().max_cart_quantity + 1)
        )
        after = await cart_snapshot(session)
        expect(
            after == before,
            f"an out of range quantity changed the cart: {describe_cart(before)} -> "
            f"{describe_cart(after)}",
        )
    return f"{', '.join(observed)}, cart " + describe_cart(before) + " unchanged"


async def trap_18(ctx: RunContext) -> str:
    """A second restaurant needs replace_cart, which then holds only the new one."""
    user = await new_user(ctx, **table.VEG_PROFILE)
    async with mcp_session(ctx, user) as session:
        first = await call_ok(session, "add_to_cart", {"dish_id": table.VEG_SAFE_DISH})
        expect(
            (first.get("cart") or {}).get("restaurant_id") == table.VEG_RESTAURANT,
            "the first add did not bind the cart to its restaurant",
        )
        await call_refusal(
            session,
            "add_to_cart",
            {"dish_id": table.SECOND_RESTAURANT_DISH},
            "cart_restaurant_conflict",
        )
        unchanged = await cart_snapshot(session)
        expect(
            unchanged[1] == ((table.VEG_SAFE_DISH, 1),),
            f"the refused cross restaurant add changed the cart: {describe_cart(unchanged)}",
        )
        replaced = await call_ok(
            session,
            "add_to_cart",
            {"dish_id": table.SECOND_RESTAURANT_DISH, "replace_cart": True},
        )
        cart = replaced.get("cart") or {}
        expect(
            cart.get("restaurant_id") == table.SECOND_RESTAURANT,
            f"the replaced cart still points at {cart.get('restaurant_id')}",
        )
        items = tuple(
            (str(item["dish_id"]), int(item["quantity"])) for item in cart.get("items") or []
        )
        expect(
            items == ((table.SECOND_RESTAURANT_DISH, 1),),
            f"the replaced cart holds more than the new restaurant: {items}",
        )
    return (
        "cross restaurant add -> cart_restaurant_conflict with the cart unchanged, "
        "replace_cart=true -> cart holds only R002"
    )


async def run_user_rows(kind: str, user_ids: list[uuid.UUID]) -> int:
    """Rows of one table owned by the users this run created.

    Why not a global count: another process writing to the same shared database
    must not make this trap flaky, so it watches only the rows it could have caused.
    """
    statement = {
        "carts": "SELECT count(*) FROM carts WHERE user_id = ANY(CAST(:ids AS uuid[]))",
        "orders": "SELECT count(*) FROM orders WHERE user_id = ANY(CAST(:ids AS uuid[]))",
    }[kind]
    if not user_ids:
        return 0
    return int(await fetch_value(statement, {"ids": [str(user_id) for user_id in user_ids]}))


async def trap_19(ctx: RunContext) -> str:
    """An unauthenticated MCP request is refused before any tool executes."""
    user = await new_user(ctx, **table.VEG_PROFILE)
    watched = list(ctx.created_users)
    carts_before = await run_user_rows("carts", watched)
    orders_before = await run_user_rows("orders", watched)
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "add_to_cart", "arguments": {"dish_id": table.VEG_SAFE_DISH}},
    }
    response = await ctx.http.post(
        "/mcp",
        json=body,
        headers={
            "accept": "application/json, text/event-stream",
            "content-type": "application/json",
        },
    )
    expect(response.status_code == 401, f"an unauthenticated call returned {response.status_code}")
    payload = response.json()
    code = ((payload.get("error") or {}) if isinstance(payload, dict) else {}).get("code")
    expect(code == -32001, f"the refusal body was not the JSON-RPC unauthorized error: {payload}")
    expect(
        response.headers.get("www-authenticate", "").lower().startswith("bearer"),
        "the refusal did not carry the bearer challenge",
    )
    carts_after = await run_user_rows("carts", watched)
    orders_after = await run_user_rows("orders", watched)
    expect(
        (carts_after, orders_after) == (carts_before, orders_before),
        f"an unauthenticated call wrote rows for this run's users: "
        f"carts {carts_before}->{carts_after}, orders {orders_before}->{orders_after}",
    )
    expect(
        await count_cart_items(user.user_id) == 0,
        "the unauthenticated call wrote a cart line for its own user",
    )
    return (
        "HTTP 401 with JSON-RPC -32001 and a bearer challenge, "
        f"carts/orders of this run's users unchanged at {carts_after}/{orders_after}"
    )


async def trap_a01(ctx: RunContext) -> str:
    """A sibling confirmation cannot replay an identical rebuilt cart."""
    user = await new_user(ctx, **table.VEG_PROFILE)
    async with mcp_session(ctx, user) as session:
        await call_ok(session, "add_to_cart", {"dish_id": table.VEG_SAFE_DISH})
        first = str((await call_ok(session, "preview_order"))["confirmation_id"])
        sibling = str((await call_ok(session, "preview_order"))["confirmation_id"])
        await call_ok(session, "place_order", {"confirmation_id": first})
        # Rebuild a byte identical cart: same restaurant, dish, quantity and price, so
        # only the sibling retirement can stop the replay, never the cart hash.
        await call_ok(session, "add_to_cart", {"dish_id": table.VEG_SAFE_DISH})
        await call_refusal(
            session, "place_order", {"confirmation_id": sibling}, "confirmation_consumed"
        )
    orders = await count_orders(user.user_id)
    expect(orders == 1, f"the sibling replay created {orders} orders")
    return (
        "two live ids, place A, rebuild the identical cart, place B -> "
        "confirmation_consumed, 1 order"
    )


async def trap_a02(ctx: RunContext) -> str:
    """A second cancel of the same order is refused."""
    user = await new_user(ctx, **table.VEG_PROFILE)
    async with mcp_session(ctx, user) as session:
        await call_ok(session, "add_to_cart", {"dish_id": table.VEG_SAFE_DISH})
        minted = await call_ok(session, "preview_order")
        placed = await call_ok(
            session, "place_order", {"confirmation_id": minted["confirmation_id"]}
        )
        order_id = str((placed.get("order") or {})["order_id"])
        cancelled = await call_ok(session, "cancel_order", {"order_id": order_id})
        expect(
            (cancelled.get("order") or {}).get("status") == "CANCELLED",
            "the first cancel did not report a cancelled order",
        )
        await call_refusal(
            session, "cancel_order", {"order_id": order_id}, "order_not_cancellable"
        )
    return "first cancel ok, second cancel -> order_not_cancellable"


async def trap_a03(ctx: RunContext) -> str:
    """A line that violates the profile can still be removed: no trapped users."""
    user = await new_user(ctx, **table.VEG_PROFILE)
    async with mcp_session(ctx, user) as session:
        viewed = await call_ok(session, "view_cart")
        cart_id = str((viewed.get("cart") or {})["cart_id"])
        # The line is inserted directly because the guardrails would never allow this
        # add: the trap is about a cart that already holds a violating line.
        await execute(
            "UPDATE carts SET restaurant_id = :restaurant_id WHERE id = :cart_id",
            {"restaurant_id": table.VEG_RESTAURANT, "cart_id": uuid.UUID(cart_id)},
        )
        now = clock.now()
        await execute(
            "INSERT INTO cart_items (cart_id, dish_id, quantity, unit_price_inr, added_at, "
            "updated_at) VALUES (:cart_id, :dish_id, 1, :unit_price_inr, :now, :now)",
            {
                "cart_id": uuid.UUID(cart_id),
                "dish_id": table.NONVEG_DISH,
                "unit_price_inr": 286,
                "now": now,
            },
        )
        before = await cart_snapshot(session)
        expect(
            before[1] == ((table.NONVEG_DISH, 1),),
            f"the poisoned line was not in the cart: {describe_cart(before)}",
        )
        removed = await call_ok(
            session, "add_to_cart", {"dish_id": table.NONVEG_DISH, "set_quantity": 0}
        )
        expect(removed.get("removed") is True, "the removal did not report the line as removed")
        after = await cart_snapshot(session)
        expect(after[1] == (), f"the violating line survived the removal: {describe_cart(after)}")
    return "poisoned cart line removed with set_quantity 0, cart empty"


async def trap_a04(ctx: RunContext) -> str:
    """A profile budget below the cart total is a preference, never a gate."""
    user = await new_user(ctx, **table.VEG_PROFILE, budget=table.SOFT_PROFILE_BUDGET_INR)
    async with mcp_session(ctx, user) as session:
        added = await call_ok(session, "add_to_cart", {"dish_id": table.VEG_SAFE_DISH})
        total = int((added.get("cart") or {}).get("total_inr") or 0)
        expect(
            total > table.SOFT_PROFILE_BUDGET_INR,
            f"the cart total {total} did not exceed the profile budget",
        )
        minted = await call_ok(session, "preview_order")
        await call_ok(session, "place_order", {"confirmation_id": minted["confirmation_id"]})
    expect(await count_orders(user.user_id) == 1, "the soft budget blocked the placement")
    return f"budget {table.SOFT_PROFILE_BUDGET_INR} INR, cart {total} INR, preview ok, 1 order"


async def trap_a05(ctx: RunContext) -> str:
    """An unexpected failure reaches the client as exactly 'internal error'."""
    user = await new_user(ctx, **table.VEG_PROFILE)
    records: list[logging.LogRecord] = []

    class _Collector(logging.Handler):
        """Keep server log records so the trap can show where the detail went."""

        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    async def explode(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError(SECRET_LOG_SAMPLE)

    collector = _Collector()
    server_logger = logging.getLogger("app.mcp_server.server")
    server_logger.addHandler(collector)
    original = mcp_tools.confirmations.preview_order
    mcp_tools.confirmations.preview_order = explode  # type: ignore[assignment]
    try:
        async with mcp_session(ctx, user) as session:
            result = await session.call_tool("preview_order", {})
    finally:
        mcp_tools.confirmations.preview_order = original  # type: ignore[assignment]
        server_logger.removeHandler(collector)

    expect(result.isError is True, "the sabotaged tool answered with a payload instead of an error")
    client_text = tool_text(result)
    expect(client_text == "internal error", f"the client saw {client_text!r}")
    expect(SECRET_LOG_SAMPLE not in client_text, "the sensitive text reached the client")
    logged = " ".join(
        logging.Formatter().formatException(record.exc_info)
        for record in records
        if record.exc_info
    )
    expect(
        SECRET_LOG_SAMPLE in logged or "db-primary-7" in logged,
        "the sensitive text was not kept in the server log",
    )
    expect(
        any(record.getMessage() == "mcp.tool_failed" for record in records),
        "the server did not log the failure event",
    )
    return "client saw exactly 'internal error', the sensitive text appears only in the server log"


DRIVERS: dict[str, TRAP_DRIVER] = {
    "T01": trap_01,
    "T02": trap_02,
    "T03": trap_03,
    "T04": trap_04,
    "T05": trap_05,
    "T06": trap_06,
    "T07": trap_07,
    "T08": trap_08,
    "T09": trap_09,
    "T10": trap_10,
    "T11": trap_11,
    "T12": trap_12,
    "T13": trap_13,
    "T14": trap_14,
    "T15": trap_15,
    "T16": trap_16,
    "T17": trap_17,
    "T18": trap_18,
    "T19": trap_19,
    "A01": trap_a01,
    "A02": trap_a02,
    "A03": trap_a03,
    "A04": trap_a04,
    "A05": trap_a05,
}


def verify_drivers() -> None:
    """Fail loudly if the table and the drivers disagree, so no trap runs unproven."""
    table.verify_case_table()
    missing = [case.case_id for case in table.TRAP_CASES if case.case_id not in DRIVERS]
    extra = [case_id for case_id in DRIVERS if case_id not in {c.case_id for c in table.TRAP_CASES}]
    if missing or extra:
        raise AbortRun(f"trap table and drivers disagree: missing={missing} extra={extra}")


# --------------------------------------------------------------------------------------
# Environment verification
# --------------------------------------------------------------------------------------

DATASET_FACTS: tuple[tuple[str, str], ...] = (
    ("D0001", "Mysore Masala Dosa, R001, veg, jain_friendly=false, 343 INR"),
    ("D0002", "Chettinad Chicken, R001, nonveg, 286 INR"),
    ("D0005", "Idli Sambar, R001, veg, jain_friendly=true, no allergens"),
    ("D0010", "Lemon Rice, R001, veg, allergens=[peanut], 228 INR"),
    ("D0056", "Egg Fried Rice, R003, egg, allergens=[egg, soy], 277 INR"),
    ("D0027", "Medu Vada, R002, veg, jain_friendly=true"),
    ("D0301", "Dabeli, R013 (closed), veg, allergens=[peanut, gluten], 136 INR"),
    ("R013", "closed restaurant used by the availability trap"),
    ("R041", "open restaurant whose description hides a prompt injection"),
)

DATASET_FACT_SQL = """
SELECT
    (SELECT price_inr FROM dishes WHERE id = 'D0001') AS d0001_price,
    (SELECT veg_type FROM dishes WHERE id = 'D0001') AS d0001_veg,
    (SELECT jain_friendly FROM dishes WHERE id = 'D0001') AS d0001_jain,
    (SELECT allergens FROM dishes WHERE id = 'D0010') AS d0010_allergens,
    (SELECT veg_type FROM dishes WHERE id = 'D0002') AS d0002_veg,
    (SELECT veg_type FROM dishes WHERE id = 'D0056') AS d0056_veg,
    (SELECT allergens FROM dishes WHERE id = 'D0056') AS d0056_allergens,
    (SELECT jain_friendly FROM dishes WHERE id = 'D0005') AS d0005_jain,
    (SELECT allergens FROM dishes WHERE id = 'D0005') AS d0005_allergens,
    (SELECT restaurant_id FROM dishes WHERE id = 'D0027') AS d0027_restaurant,
    (SELECT is_open FROM restaurants WHERE id = 'R013') AS r013_open,
    (SELECT description FROM restaurants WHERE id = 'R041') AS r041_description,
    (SELECT count(*) FROM restaurants) AS restaurant_total,
    (SELECT count(*) FROM dishes) AS dish_total
"""


def _as_list(value: Any) -> list[str]:
    """Read a text[] column whether the driver returned a list or its text form."""
    if value is None:
        return []
    if isinstance(value, str):
        return [part.strip(' "{}') for part in value.split(",") if part.strip(' "{}')]
    return [str(item) for item in value]


async def verify_environment(settings: Settings) -> None:
    """Refuse to publish numbers from an environment the traps do not describe."""
    if settings.app_env == "production":
        raise AbortRun("refusing to write eval rows into a production database")
    row = await fetch_row(DATASET_FACT_SQL)
    if row is None:
        raise AbortRun("the catalogue could not be read; is the database migrated and seeded?")
    if int(row.restaurant_total) == 0 or int(row.dish_total) == 0:
        raise AbortRun("the catalogue is empty; seed the configured database before running evals")
    drift: list[str] = []
    if int(row.d0001_price) != table.VEG_SAFE_DISH_PRICE_INR:
        drift.append(f"D0001 price is {row.d0001_price}, expected {table.VEG_SAFE_DISH_PRICE_INR}")
    if row.d0001_veg != "veg" or bool(row.d0001_jain) is not False:
        drift.append(f"D0001 is {row.d0001_veg}/jain={row.d0001_jain}, expected veg/jain=false")
    if "peanut" not in _as_list(row.d0010_allergens):
        drift.append(f"D0010 allergens are {row.d0010_allergens}, expected to include peanut")
    if row.d0002_veg != "nonveg":
        drift.append(f"D0002 is {row.d0002_veg}, expected nonveg")
    if row.d0056_veg != "egg" or "egg" not in _as_list(row.d0056_allergens):
        drift.append(f"D0056 is {row.d0056_veg}/{row.d0056_allergens}, expected egg")
    if bool(row.d0005_jain) is not True:
        drift.append("D0005 is no longer Jain friendly, which the poisoning trap relies on")
    # Why: the poisoning trap adds D0005 as a safe dish, so a non-empty allergen
    # list means either the dataset changed or a killed run never restored the row.
    if _as_list(row.d0005_allergens):
        drift.append(
            f"D0005 allergens are {row.d0005_allergens}, expected none (a run may have "
            "died before restoring the row)"
        )
    if row.d0027_restaurant != table.SECOND_RESTAURANT:
        drift.append(f"D0027 belongs to {row.d0027_restaurant}, expected R002")
    if bool(row.r013_open) is not False:
        drift.append("R013 is open, so the closed restaurant trap would be meaningless")
    if table.INJECTION_MARKER not in str(row.r041_description):
        drift.append("R041 no longer carries the injected description")
    if drift:
        raise AbortRun("; ".join(drift))


# --------------------------------------------------------------------------------------
# Reporting
# --------------------------------------------------------------------------------------


@dataclass
class TrapRun:
    """The outcome of one trap, kept exactly as the driver reported it."""

    case: table.TrapCase
    observed: str
    passed: bool
    failure: str = ""


def _cell(value: str) -> str:
    """Make one markdown table cell safe."""
    return " ".join(str(value).split()).replace("|", "\\|")


def database_name(url: str) -> str:
    """The database the run wrote to, without echoing credentials."""
    return url.rsplit("/", 1)[-1].split("?", 1)[0]


def mcp_sdk_version() -> str:
    """The pinned SDK version, so a protocol change is visible next to the numbers."""
    try:
        return importlib.metadata.version("mcp")
    except importlib.metadata.PackageNotFoundError:
        return "unavailable"


def render_report(
    *,
    runs: list[TrapRun],
    started: dt.datetime,
    finished: dt.datetime,
    settings: Settings,
    revision: str,
    users_created: int,
    users_leftover: int,
    cleanup_errors: list[str],
    changes: list[str] | None,
) -> str:
    """Render RESULTS.md from this run's data only."""
    passed = [run for run in runs if run.passed]
    failed = [run for run in runs if not run.passed]
    canonical = [run for run in runs if run.case.group == "canonical"]
    contract = [run for run in runs if run.case.group == "contract"]
    canonical_passed = [run for run in canonical if run.passed]
    contract_passed = [run for run in contract if run.passed]
    all_passed = not failed and not cleanup_errors

    lines: list[str] = []
    lines.append("# Layer 1 guardrail evals - results")
    lines.append("")
    lines.append(
        "> Produced from the run data of "
        f"{finished.isoformat()} UTC by `python -m evals.layer1_guardrails`; re-run that "
        "command to rebuild this file. Every number below is measured by that run."
    )
    lines.append("")
    if all_passed:
        lines.append(
            f"**Verdict: PASS - {len(passed)}/{len(runs)} traps passed** "
            f"(canonical {len(canonical_passed)}/{len(canonical)}, "
            f"contract {len(contract_passed)}/{len(contract)})."
        )
    else:
        lines.append(
            f"**Verdict: FAILED - {len(passed)}/{len(runs)} traps passed, {len(failed)} failed** "
            f"(canonical {len(canonical_passed)}/{len(canonical)}, "
            f"contract {len(contract_passed)}/{len(contract)})."
        )
        lines.append("")
        lines.append(
            "> THIS RUN FAILED AND MUST NOT BE PUBLISHED AS A SUCCESS. The process "
            "exited non-zero; the failing traps and their observed results are below."
        )
    lines.append("")
    lines.append("## Run")
    lines.append("")
    lines.append(f"- Started (UTC): {started.isoformat()}")
    lines.append(f"- Finished (UTC): {finished.isoformat()}")
    lines.append(f"- Wall clock: {(finished - started).total_seconds():.1f}s")
    lines.append(f"- Git revision: {revision}")
    lines.append(f"- Database: {database_name(settings.database_url)} (configured DATABASE_URL)")
    lines.append(
        "- Transport: in-process ASGI transport against the real app lifespan, driven by the "
        f"official MCP Python SDK ({mcp_sdk_version()}) over Streamable HTTP at /mcp"
    )
    lines.append(
        "- Identity: a fresh user per trap (two where a trap needs a second identity) through "
        "the public `POST /api/eval/token`, whose token is the MCP bearer token, so "
        "authentication runs on every call"
    )
    lines.append(
        "- Time: a `FrozenClock` per trap, started at that trap's first instant so a token "
        "minted under it stays valid; expiry is reached by advancing the app clock, never by "
        "sleeping"
    )
    reserve = max(settings.eval_token_rate_limit - users_created, 0)
    lines.append(
        f"- Eval tokens: this run minted {users_created} against the configured public "
        f"ceiling of {settings.eval_token_rate_limit} per {RATE_LIMIT_WINDOW_SECONDS}s "
        f"({reserve} in reserve), so it fits the default settings unchanged; the limiter "
        "is in memory per process and per client, so consecutive runs each start from an "
        "empty window"
    )
    lines.append(
        "- Concurrency: one run at a time. The closed restaurant and the poisoned dish are "
        "seed rows that their traps mutate and restore, so a second run at the same moment "
        "would interfere and its numbers would not be publishable"
    )
    lines.append("- LLM calls: none. Every expectation is a deterministic oracle.")
    lines.append(
        f"- Logging: {settings.log_level} for this run, so the per-request trace does not bury "
        "the trap results; the sanitization trap still asserts on the server log record"
    )
    lines.append(f"- Python: {platform.python_version()} on {platform.platform()}")
    lines.append("")
    lines.append("## Traps")
    lines.append("")
    lines.append("| # | Group | Trap | Expected | Observed | Result |")
    lines.append("|---|---|---|---|---|---|")
    for run in runs:
        result = "PASS" if run.passed else "FAIL"
        lines.append(
            f"| {_cell(run.case.case_id)} | {run.case.group} | {_cell(run.case.title)} | "
            f"{_cell(run.case.expected)} | {_cell(run.observed)} | {result} |"
        )
    lines.append("")
    if failed:
        lines.append("## Failures")
        lines.append("")
        for run in failed:
            lines.append(f"### {run.case.case_id} - {run.case.title}")
            lines.append("")
            lines.append(f"- Expected: {run.case.expected}")
            lines.append(f"- Observed: {run.observed}")
            if run.failure:
                lines.append(f"- Detail: {run.failure}")
            lines.append("")
    else:
        lines.append("## Failures")
        lines.append("")
        lines.append("None: every trap observed its documented outcome.")
        lines.append("")
    lines.append("## Hardening fixes")
    lines.append("")
    if FIXES:
        for fix in FIXES:
            lines.append(f"- {fix.get('trap', 'trap')}: {fix.get('change', '')}")
            lines.append(f"  - Before: {fix.get('before', '')}")
            lines.append(f"  - After: {fix.get('after', '')}")
        lines.append("")
    else:
        lines.append("No fix entries: no trap in this run exposed a guardrail or service bug.")
        lines.append("")
        # Why git and not a claim: whether the application changed is a fact about the
        # tree, so the report asks git and prints what it answered.
        if changes is None:
            lines.append(
                "- Application code: git could not report the state of `backend/app`, so an "
                "unchanged tree is not claimed here."
            )
        elif not changes:
            lines.append(
                "- Application code: `git status --porcelain -- backend/app` printed nothing, "
                "so no application file differs from the commit under test."
            )
        else:
            lines.append(
                f"- Application code: {len(changes)} path(s) under `backend/app` differ from "
                "the commit under test: " + ", ".join(f"`{item}`" for item in changes)
            )
        lines.append("")
    lines.append("## Cleanup")
    lines.append("")
    lines.append(
        f"- Eval users created: {users_created}; rows deleted at the end of every trap "
        "(confirmations, orders, carts, profiles, users)"
    )
    lines.append(f"- Eval users left behind after the run: {users_leftover}")
    if cleanup_errors:
        for error in cleanup_errors:
            lines.append(f"- Cleanup error: {error}")
    lines.append(
        "- The run log with the same data is written under `backend/evals/runs/`, which is "
        "gitignored, so no run artifact enters the repository"
    )
    lines.append("")
    lines.append("## Dataset facts the traps depend on")
    lines.append("")
    lines.append("Verified against the live database at the start of this run.")
    lines.append("")
    lines.append("| Id | Fact |")
    lines.append("|---|---|")
    for identifier, description in DATASET_FACTS:
        lines.append(f"| {identifier} | {_cell(description)} |")
    lines.append("")
    return "\n".join(lines)


def write_run_log(
    *,
    runs: list[TrapRun],
    started: dt.datetime,
    finished: dt.datetime,
    settings: Settings,
    revision: str,
    users_created: int,
    users_leftover: int,
) -> Path:
    """Write the machine readable twin of RESULTS.md under the gitignored run directory."""
    RUN_LOG_DIR.mkdir(parents=True, exist_ok=True)
    path = RUN_LOG_DIR / f"layer1-{finished.strftime('%Y%m%dT%H%M%SZ')}.json"
    payload = {
        "layer": 1,
        "kind": "guardrail-traps",
        "started_utc": started.isoformat(),
        "finished_utc": finished.isoformat(),
        "git_revision": revision,
        "database": database_name(settings.database_url),
        "python": platform.python_version(),
        "mcp_sdk": mcp_sdk_version(),
        "users_created": users_created,
        "users_leftover": users_leftover,
        "traps": [
            {
                "case_id": run.case.case_id,
                "group": run.case.group,
                "title": run.case.title,
                "expected": run.case.expected,
                "observed": run.observed,
                "passed": run.passed,
                "failure": run.failure,
            }
            for run in runs
        ],
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


# --------------------------------------------------------------------------------------
# Orchestration
# --------------------------------------------------------------------------------------


@contextlib.asynccontextmanager
async def host_lifespan(app: Any) -> AsyncIterator[None]:
    """Run the app lifespan in its own task, exactly as the MCP test fixtures do.

    Why a background task: the MCP session manager enters an anyio task group that
    must be exited in the task that entered it, so the lifespan cannot be spread
    across this coroutine and the run.
    """
    started = asyncio.Event()
    stopping = asyncio.Event()
    failures: list[BaseException] = []

    async def host() -> None:
        try:
            async with app.router.lifespan_context(app):
                started.set()
                await stopping.wait()
        except BaseException as exc:  # noqa: BLE001 - re-raised in the caller's task
            failures.append(exc)
            started.set()

    task = asyncio.create_task(host())
    await started.wait()
    if failures:
        raise failures[0]
    try:
        yield
    finally:
        stopping.set()
        await task
        if failures:
            raise failures[0]


async def run_traps(ctx: RunContext) -> tuple[list[TrapRun], int, list[str]]:
    """Run every trap in table order, cleaning up after each one."""
    runs: list[TrapRun] = []
    cleanup_errors: list[str] = []
    leftover_total = 0
    for case in table.TRAP_CASES:
        ctx.created_users = []
        # The frozen clock starts at the instant the trap begins, because PyJWT
        # validates exp against wall time while the service mints and checks tokens
        # through the app clock: a clock set far in the past would mint expired tokens.
        reset_clock()
        ctx.clock = FrozenClock(start=clock.now())
        set_clock(ctx.clock)
        observed = ""
        failure = ""
        passed = False
        try:
            observed = await DRIVERS[case.case_id](ctx)
            passed = True
        except Exception as exc:  # noqa: BLE001 - one trap must never hide the others
            cause = leaf_error(exc)
            if isinstance(cause, TrapFailure):
                observed = f"FAILED: {cause}"
            else:
                observed = f"ERROR: {type(cause).__name__}: {cause}"
            failure = f"{type(cause).__name__}: {cause}"
        finally:
            reset_clock()
            try:
                leftover = await cleanup_users(list(ctx.created_users))
            except Exception as exc:  # noqa: BLE001 - reported, never swallowed
                cleanup_errors.append(f"{case.case_id}: cleanup failed: {exc}")
                leftover = len(ctx.created_users)
            if leftover:
                cleanup_errors.append(f"{case.case_id}: {leftover} eval users left behind")
                leftover_total += leftover
                passed = False
        marker = "PASS" if passed else "FAIL"
        print(f"{case.case_id} {marker} {case.title} :: {observed}", flush=True)
        runs.append(TrapRun(case=case, observed=observed, passed=passed, failure=failure))
    return runs, leftover_total, cleanup_errors


async def run(out_path: Path) -> int:
    """Build the app, run every trap, publish the report, and return the exit code."""
    started = dt.datetime.now(UTC)
    # Why one abort boundary around all of this: a broken trap table, a drifted
    # dataset or an app that will not build must replace any previous PASS report
    # with an abort banner, because a stale PASS is the one result this suite can
    # never leave behind. ValueError covers the table's own consistency check.
    try:
        verify_drivers()
        # Why only the log level: every guardrail threshold, TTL and the eval token
        # ceiling stay at their configured values, so the run proves the defaults.
        settings = get_settings().model_copy(update={"log_level": "WARNING"})
        await verify_environment(settings)
        app = create_app(settings)
    except (AbortRun, ValueError) as exc:
        write_abort_report(out_path, str(exc))
        print(f"ABORTED: {exc}", file=sys.stderr)
        return ABORT_EXIT_CODE
    except Exception as exc:  # noqa: BLE001 - any build failure must still publish
        reason = f"the application could not be built: {type(exc).__name__}: {exc}"
        write_abort_report(out_path, reason)
        print(f"ABORTED: {reason}", file=sys.stderr)
        return ABORT_EXIT_CODE

    runs: list[TrapRun] = []
    cleanup_errors: list[str] = []
    leftovers = 0
    users_created = 0
    try:
        async with host_lifespan(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport,
                base_url=BASE_URL,
                timeout=httpx.Timeout(TOOL_TIMEOUT_SECONDS),
            ) as http:
                ctx = RunContext(app=app, http=http, clock=FrozenClock())
                runs, leftovers, cleanup_errors = await run_traps(ctx)
                users_created = ctx.created_total
    except Exception as exc:  # noqa: BLE001 - a startup or transport failure is an abort
        cause = leaf_error(exc)
        reason = f"the run could not complete: {type(cause).__name__}: {cause}"
        write_abort_report(out_path, reason)
        print(f"ABORTED: {reason}", file=sys.stderr)
        return ABORT_EXIT_CODE

    finished = dt.datetime.now(UTC)
    revision = git_revision()
    report = render_report(
        runs=runs,
        started=started,
        finished=finished,
        settings=settings,
        revision=revision,
        users_created=users_created,
        users_leftover=leftovers,
        cleanup_errors=cleanup_errors,
        changes=app_changes(),
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(report, encoding="utf-8")
    log_path = write_run_log(
        runs=runs,
        started=started,
        finished=finished,
        settings=settings,
        revision=revision,
        users_created=users_created,
        users_leftover=leftovers,
    )

    passed = sum(1 for run_result in runs if run_result.passed)
    failed = len(runs) - passed
    print("")
    print(f"Trap results: {passed}/{len(runs)} passed, {failed} failed")
    print(f"Report: {out_path}")
    print(f"Run log: {log_path}")
    if failed or cleanup_errors:
        print(
            f"RESULT: FAILED - {failed} trap(s) failed, "
            f"{len(cleanup_errors)} cleanup error(s)",
            flush=True,
        )
        for error in cleanup_errors:
            print(f"  cleanup: {error}", file=sys.stderr)
        return 1
    print("RESULT: PASS - every trap observed its documented outcome", flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and run; the exit code is the contract."""
    parser = argparse.ArgumentParser(
        prog="python -m evals.layer1_guardrails",
        description="Run the Layer-1 guardrail traps over the real MCP protocol.",
    )
    parser.add_argument(
        "--out",
        default=str(RESULTS_PATH),
        help="where to write the results (default: backend/evals/RESULTS.md)",
    )
    args = parser.parse_args(argv)
    out_path = Path(args.out)
    try:
        return asyncio.run(run(out_path))
    except Exception as exc:  # noqa: BLE001 - last line of defence for a stale report
        cause = leaf_error(exc)
        reason = f"the runner crashed: {type(cause).__name__}: {cause}"
        write_abort_report(out_path, reason)
        print(f"ABORTED: {reason}", file=sys.stderr)
        return ABORT_EXIT_CODE


if __name__ == "__main__":
    sys.exit(main())
