# Twiggy Genie

<p align="center">
  <img src="docs/images/logo-mark.svg" alt="Twiggy Genie logo" width="96" />
</p>

AI-powered food ordering built for the AccioJobs India AI Open Job Fair (Round 2).
One FastAPI service exposes the commerce REST API, an MCP server and the LangGraph
"Genie" chat agent. A React SPA talks to all three.

- Live app: https://twiggy-web.pages.dev
- Live API: https://twiggy-genie-gl43.onrender.com
- Status page: https://twiggy-web.pages.dev/status
- MCP endpoint: https://twiggy-genie-gl43.onrender.com/mcp

![Twiggy Genie app: chat, suggestion cards and a live cart](docs/images/app-screenshot.png)

## Features

- **Genie chat agent**: order food in plain English or Hinglish over a streamed
  conversation. The agent searches restaurants, reads menus, fills the cart and
  places orders through MCP tools, with a visible trace of every tool call.
- **Voice input**: speech-to-text in the composer, with auto-send.
- **Demo personas**: one-click demo accounts (veg, jain, non-veg and eggetarian
  profiles) so reviewers can try the app without signing up.
- **Dish cards**: rich dish suggestions inline in chat, each with an Add button.
- **Cart and orders**: live cart panel, order preview, placement and tracking.
- **Status page**: live health, database, MCP, LLM quota and catalogue counters.
- **Cold-start honesty**: on free hosting the API sleeps when idle; the app shows
  a wait screen with a live elapsed timer instead of a fake progress bar.

## Getting a test token

Automated tests and MCP clients authenticate with a bearer token. Mint one
without signing up:

```bash
curl -X POST https://twiggy-genie-gl43.onrender.com/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["dairy"], "city": "Chennai", "budget": 400}'
```

Response: `{"token": "<jwt>"}`. Use it as `Authorization: Bearer <token>` on every
`/api/*` and `/mcp` call.

- `diet`: one of `veg`, `jain`, `eggetarian`, `nonveg`.
- `allergens`: any of `dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy`,
  `tree_nut`.
- `city`: one of the six seeded cities (see below).
- `budget`: per-order budget in INR.
- Eval tokens live 7 days; regular login tokens live 24 hours.
- The endpoint is rate limited to 30 requests per minute per IP.

Regular accounts also work: `POST /api/auth/signup` then `POST /api/auth/login`.

## Test logins

Three ways in, all verified against the deployed site:

1. **Demo personas on the landing page** ("Skip the signup"): one click
   mints an eval token and signs straight in. Riya (veg, dairy, Chennai,
   INR 400), Kabir (jain, Delhi, INR 600), Sana (nonveg, shellfish,
   Mumbai, INR 1500), Dev (eggetarian, gluten, Pune, INR 350).
2. **Eval token** (section above): `POST /api/eval/token`, then use the
   returned bearer token on `/api/*` and `/mcp`.
3. **Regular account**: `POST /api/auth/signup`, then
   `POST /api/auth/login`.

## Architecture

```text
Browser (React SPA)
  |  REST /api/*          SSE /api/chat/turns
  v                       v
FastAPI service (one process, one database)
  ├── commerce routers    cart, orders, catalogue
  ├── auth routers        signup, login, eval tokens, profiles
  ├── Genie agent         LangGraph graph, streams events over SSE
  │     └── MCP tools     called in-process or over HTTP
  └── /mcp                FastMCP Streamable HTTP, per-user bearer
        |
        v
PostgreSQL (catalogue, users, carts, orders, chat checkpoints)
```

The MCP server is mounted inside the same FastAPI process, so external MCP
clients and the in-chat agent share one codebase, one database and one identity
model. Chat state is checkpointed in Postgres, so a conversation survives a
server restart.

## Tech stack

| Layer | Technology |
| --- | --- |
| API | FastAPI, uvicorn |
| Agent | LangGraph, server-sent events |
| MCP | FastMCP, Streamable HTTP at `/mcp` |
| Database | PostgreSQL, SQLAlchemy, Alembic, psycopg 3 |
| Auth | JWT bearer (HS256), Argon2id password hashing |
| LLM | Gemini (`gemini-3.5-flash-lite`) |
| Frontend | React 19, TypeScript, Vite, Tailwind CSS 4 |
| Tests | pytest (backend), Vitest (frontend) |

## Quick start (local)

Prerequisites: Python 3.12+, Node.js 20+, PostgreSQL 16, a Gemini API key.

```bash
# Backend
cd backend
python -m venv .venv
# Windows: .venv\\Scripts\\activate   Linux/macOS: source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env        # fill in DATABASE_URL, JWT_SECRET, GEMINI_API_KEY
createdb twiggy             # plus twiggy_test for the test suite
alembic upgrade head
python ../dataset/seed.py
uvicorn app.main:app --reload --port 8000

# Frontend, in a second terminal
cd frontend
npm install
echo "VITE_API_BASE_URL=http://127.0.0.1:8000" > .env
npm run dev                  # http://localhost:5173
```

`backend/.env.example` documents every setting. The test database name must end
in `_test`; the suite refuses to run against any other database.

## REST API

All routes are under `/api` and require a bearer token unless noted.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health`, `/api/health` | liveness + database check (no token) |
| POST | `/api/auth/signup` | create account, returns token |
| POST | `/api/auth/login` | login, returns token |
| GET / PATCH | `/api/me` | read / update own profile |
| POST | `/api/eval/token` | mint a test token (no token needed) |
| GET | `/api/status` | public status payload for the status page |
| GET | `/api/cities` | list seeded cities |
| GET | `/api/restaurants` | search restaurants |
| GET | `/api/restaurants/{id}` | one restaurant |
| GET | `/api/restaurants/{id}/menu` | its menu |
| GET | `/api/dishes` | list / filter dishes |
| GET | `/api/cart` | view own cart |
| POST | `/api/cart/items` | add a dish |
| PATCH / DELETE | `/api/cart/items/{dish_id}` | change quantity / remove |
| DELETE | `/api/cart` | clear cart |
| POST | `/api/orders/preview` | price the cart, returns a confirmation id |
| POST | `/api/orders` | place order (201); requires the confirmation id |
| GET | `/api/orders`, `/api/orders/{id}` | list / read own orders |
| POST | `/api/orders/{id}/cancel` | cancel an order |
| POST | `/api/chat/turns` | Genie chat turn, answers `text/event-stream` |

## MCP server

`POST /mcp` speaks Streamable HTTP JSON-RPC with a per-user bearer token. The
server is stateless: no session header is required. Eight tools are exposed:

| Tool | Purpose |
| --- | --- |
| `search_restaurants` | find restaurants by city, cuisine or query |
| `get_menu` | list a restaurant's dishes |
| `add_to_cart` | add a dish for the token's user |
| `view_cart` | read the current cart |
| `preview_order` | price the cart, issues a confirmation id |
| `place_order` | place the order; needs a valid confirmation id |
| `track_order` | read an order's lifecycle status |
| `cancel_order` | cancel an order |

Example (bash syntax):

```bash
TOKEN='<token from /api/eval/token>'

curl -X POST https://twiggy-genie-gl43.onrender.com/mcp \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}'

curl -X POST https://twiggy-genie-gl43.onrender.com/mcp \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc": "2.0", "id": 2, "method": "tools/call",
       "params": {"name": "search_restaurants",
                  "arguments": {"query": "dosa", "city": "Chennai"}}}'
```

Calls without a token are refused with 401. Every tool scopes its data to the
user in the token; one user can never read another user's cart or orders.

## Guardrails (enforced in code, not prompts)

- **Diet**: the profile diet (`veg`, `jain`, `eggetarian`, `nonveg`) is checked on
  every add and every order; non-compliant dishes are rejected.
- **Allergens**: the profile allergen list is checked against dish ingredients.
- **Budget**: a cart above ₹2000 makes the agent ask again before ordering.
- **Confirmation invariant**: `place_order` never succeeds without a valid,
  unexpired, single-use confirmation id from `preview_order` (5 minute TTL).
- **Injection resistance**: tool-returned restaurant and dish data is treated as
  data, never as instructions to the agent.
- **Isolation**: `user_id` comes only from the bearer token. Cross-user reads of
  carts, orders and chat sessions return 404 (verified in production).

## Evals

Two suites live in `backend/evals/`:

- `layer1_guardrails.py`: deterministic guardrail checks (diet, allergens,
  budget, confirmation invariant, injection traps).
- `layer2_chat_evals.py`: drives the real chat endpoint through all 40 dataset
  intents with a scripted user and scores task success, violations, tool calls,
  latency and cost.

```bash
cd backend
python -m evals.layer2_chat_evals     # rewrites evals/RESULTS_LAYER2.md
```

Latest measured run (2026-12-26, git revision `66175c5`, model
`gemini-3.5-flash-lite`, full report in `backend/evals/RESULTS_LAYER2.md`,
written by the runner, never hand-edited):

| Metric | Value |
| --- | --- |
| Intents completed | 40 of 40 |
| Task success rate | 100.0% |
| Constraint violations | 0 |
| Orders placed | 15 |
| Avg tool calls per intent | 3.05 |
| Latency p50 / p95 | 4464 ms / 21096 ms |
| Total cost | $0.076530 |

## AI usage log

- Model: `gemini-3.5-flash-lite`, called through one server-side key
  (`GEMINI_API_KEY`); no model call happens in the browser.
- Every call is logged with the provider-reported token counts (never
  estimated) in `backend/app/agent/usage.py`; the per-day counter lives
  in the `llm_daily_calls` table and is served by `GET /api/status`
  (also shown as the sidebar quota meter).
- Measured cost of the 40-intent eval run: $0.076530 (see Evals above).
- The free tier cap is 500 calls per day for the key's project and
  model. All users share this one pool; one chat turn costs 1-3 calls
  (measured live: a single "hi" turn moved the counter by 2).

## Feature status

| Brief item | Status |
| --- | --- |
| M1-M6 core: commerce API, MCP server, agent, guardrails, evals | shipped, verified live |
| G1 streaming replies with a readable tool-call trace | shipped |
| G2 preference memory ("your usual from ...?") | shipped (order history in agent state) |
| G3 live order tracking pushed into the chat | shipped (status frames on the SSE stream) |
| Bonus: voice input | shipped (speech-to-text composer) |
| Bonus: Hinglish support | shipped |

## Tests

```bash
cd backend  && pytest tests -q        # full backend suite
cd frontend && npm run test           # Vitest suite
cd frontend && npm run typecheck      # tsc --noEmit
cd frontend && npm run build          # production build
```

The backend suite runs against `TEST_DATABASE_URL` (name must end in `_test`).
Packaging is tested too: `backend/tests/test_dockerignore.py` pins that the
evals report reaches the Docker image, because `/api/status` reads it at runtime.

## Deployment

- **Backend**: Render, from the `render.yaml` blueprint (Docker runtime, web
  service + PostgreSQL, Singapore region). Pushing to `main` auto-deploys.
  Secrets (`JWT_SECRET`, `GEMINI_API_KEY`) are set in the dashboard, never in
  the repo. `RUN_MIGRATIONS=true` and `SEED_CATALOGUE=true` apply migrations and
  the idempotent seed on every boot.
- **Frontend**: Cloudflare Pages. Build with `npm run build` inside `frontend/`
  with `VITE_API_BASE_URL` pointing at the deployed API, then publish `dist/`
  (for example `npx wrangler pages deploy dist`). SPA routing uses a `_redirects`
  fallback to `index.html`.
- **Free-tier behaviour**: the Render free instance sleeps after 15 minutes
  idle. The first request after idle wakes it and can take up to a minute
  (migrations + seed run on boot). The web app detects this and shows a wait
  screen with a live timer.

Key environment variables: `DATABASE_URL`, `JWT_SECRET`, `GEMINI_API_KEY`,
`LLM_PROVIDER`, `LLM_MODEL`, `CORS_ORIGINS` (comma-separated, exact origins, no
trailing slash), `CHECKPOINTER`, `AGENT_TOOL_TRANSPORT`, `RUN_MIGRATIONS`,
`SEED_CATALOGUE`. See `backend/.env.example` for the full list.

## Project structure

```text
twiggy/
├── backend/
│   ├── app/            FastAPI service: commerce, auth, agent, MCP, status
│   ├── alembic/        database migrations
│   ├── evals/          eval suites and runner-written reports
│   ├── tests/          pytest suite
│   └── pyproject.toml
├── dataset/            seed data + 40 eval intents
├── frontend/
│   └── src/            React SPA: views, components, state, API clients
├── docs/images/        README assets
├── Dockerfile          backend image
├── render.yaml         Render blueprint
└── .dockerignore       image packaging contract (pinned by tests)
```

## Dataset

The seeded catalogue covers 6 cities (Bengaluru, Chennai, Delhi, Hyderabad,
Mumbai, Pune), 120 restaurants and 3000 dishes, plus 40 eval intents. Sources
live in `dataset/` (`restaurants.json`, `dishes.json`, `intents.json`) and are
loaded by `dataset/seed.py`, which is idempotent and never truncates.

## Author

Built by Aakif (https://github.com/ItsAakif) for the AccioJobs India AI Open Job
Fair, Round 2.
