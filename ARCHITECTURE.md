# Twiggy Genie - Architecture

Companion to `README.md`. This document covers the system diagram, the data
model, and the decisions that carry real trade-offs.

## System diagram

```text
Browser (React SPA, Cloudflare Pages)
   |  REST /api/*              SSE /api/chat/turns
   v                           v
+--------------------------------------------------------------+
| FastAPI service (Render, single process)                     |
|  |-- commerce REST    catalogue, cart, orders, cities        |
|  |-- auth             signup, login, profile, eval tokens    |
|  |-- Genie agent      LangGraph graph, SSE event stream      |
|  |     `-- MCP tools  same tool code, in-process transport   |
|  `-- /mcp             FastMCP, Streamable HTTP, stateless    |
+--------------------------------------------------------------+
           |  SQLAlchemy 2 async, psycopg 3
           v
PostgreSQL (Render)
   catalogue, users, profiles, carts, orders, confirmations,
   chat checkpoints, per-call LLM accounting
```

One process serves the REST API, the MCP server and the agent, so external
MCP clients and the in-chat agent share one tool implementation, one
database and one identity model.

## Request lifecycles

**Chat turn.** `POST /api/chat/turns` runs one graph invocation and answers
`text/event-stream`: `run.start`, one event per tool call (the visible
trace), `message.end` (answer text plus up to six dish cards), and
`run.end` with per-call token usage. After an order is placed, order
status frames are pushed on the same open stream by
`app/agent/order_watch.py` (brief G3); they cost no model call and write
no checkpoint.

**Order placement.** `preview_order` prices the cart and mints a
confirmation id (single use, 5 minute TTL). `place_order` validates that
id in code, writes the order and its lines, and returns 201. The
lifecycle afterwards is resolved lazily by `app/commerce/simulator.py`,
so a status always reflects one instant, never a replay of writes.

## Data model

Eleven application tables in `backend/app/core/models.py`, plus the
LangGraph checkpointer tables in the same database:

| Table | Purpose |
| --- | --- |
| `users` | login identities (email, Argon2id hash) |
| `user_profiles` | diet, allergens, city, budget per user |
| `cities` | the six seeded cities |
| `restaurants` | 120 restaurants with hours, rating, location |
| `dishes` | 3000 dishes with veg type, allergens, price |
| `carts` | one active cart per user |
| `cart_items` | cart lines (dish, quantity) |
| `confirmations` | single-use, expiring confirmation ids |
| `orders` | placed orders with lifecycle status |
| `order_items` | the lines of a placed order |
| `llm_daily_calls` | per-day model call counter for the status page |

Rules the design enforces:

- Every user-owned row is scoped by the user id derived from the bearer
  token. No route, tool or watcher accepts a user id from a body or an
  argument, so cross-user reads return 404 (verified in production).
- A confirmation id is single use and expires after 300 seconds; another
  user's id is indistinguishable from an unknown one.
- Chat state lives in the LangGraph Postgres checkpointer, so a
  conversation survives a server restart.

## Decisions and trade-offs

**The confirmation id lives in code, not in the prompt.** `place_order`
never succeeds without a valid, unexpired, single-use id from
`preview_order`. A prompt-only confirmation would be one injected menu
text away from being bypassed; code cannot be talked out of it.

**Guardrails are deterministic modules, not prompt instructions.**
`app/guardrails/` (diet, allergens, limits, availability, checks) rejects
non-compliant adds and orders before the model's wording matters. The
trade-off is engineering effort up front instead of prompt tuning, but
hidden allergen, diet and budget traps cannot talk their way through.

**Ask versus act.** The agent acts when a request is unambiguous and
safe, and asks when information is missing or a guardrail triggers. A
parked confirmation card accepts a bare yes; any longer text is treated
as an edit and clears the card, so a confirmation cannot be smuggled
inside a longer message.

**One process for REST, MCP and agent.** Shared identity, database and
tool code, one deploy. The trade-off is no independent scaling of the
three surfaces, which is irrelevant at this scale and removes a whole
class of cross-service auth bugs.

**MCP mounted in-process, stateless Streamable HTTP.** No session header
to manage; the same eight tools serve external clients and the agent.

**Single-restaurant cart with an explicit `replace_cart` escape.**
Matches how food ordering actually works; a second restaurant's dish is
refused loudly instead of silently merging two kitchens into one order.

**Closed restaurants are hard-blocked at `place_order`** (with an
add-time warning), because lifecycle integrity beats convenience.

**The INR 2000 gate re-confirms in the graph.** An over-budget cart sets
`over_budget_disclosed` and the graph asks again; there is no ack
parameter a trap could pass to skip the question.

**Free-tier hosting with an honest interface.** Render's free instance
sleeps after 15 minutes idle and wakes in roughly 50 seconds (migrations
and the idempotent seed run on boot). The SPA answers with a wait screen
with a live elapsed timer instead of a fake progress bar. Trade-off:
cold starts in exchange for zero hosting cost.

**Eval tokens instead of seeded demo passwords.** A rate-limited mint
endpoint (30 per minute per IP) hands testers a scoped token without
signup. Trade-off: the endpoint is public by design, so it is rate
limited and issues short-lived, profile-scoped tokens.

**Packaging is a tested contract.** `.dockerignore` excludes tests and
run output but deliberately ships `evals/RESULTS_LAYER2.md`, because
`/api/status` reads it at runtime; `backend/tests/test_dockerignore.py`
pins that so the status page cannot silently lose its eval row.

**Exact dependency pins.** `backend/constraints.txt` freezes the
deployed runtime to the versions the test suite and eval runs were
measured against, so a rebuild cannot silently shift behavior.

## Security notes

- `user_id` comes only from the bearer token; bodies and tool arguments
  are never trusted for identity.
- Secrets live in environment variables only; `.env` is gitignored and
  excluded from the Docker image. JWT is HS256 with issuer and audience
  checks; passwords are hashed with Argon2id.
- CORS is an exact-origin allowlist; the eval-token endpoint is rate
  limited per IP.

## AI usage accounting

Every model call is recorded with the token counts the provider returned
(never estimated) in `app/agent/usage.py`; the per-day counter in
`llm_daily_calls` feeds `GET /api/status` and the sidebar quota meter.
The eval report's cost figures are summed from these per-call records.
