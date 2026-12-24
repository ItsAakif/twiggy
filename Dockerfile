# Twiggy Genie backend image: the REST contract, the MCP server and the Genie agent in
# one process.
#
# Why one process and not three: the brief scores a DEPLOYED MCP server that an evaluator
# points their own assistant at, and the same app already mounts that server (see
# app/main.py mount_mcp) beside the REST routes and the chat stream. Splitting them would
# mean two deployments of the same guardrails and two databases to keep in sync, for no
# capability gain.
#
# Why python:3.12-slim: pyproject.toml requires >=3.12,<3.13, and every dependency ships a
# manylinux wheel (psycopg binary, greenlet, argon2-cffi-bindings), so the image needs no
# compiler, no libpq headers and no Postgres client tools.
#
# Build context is the REPOSITORY ROOT, not backend/, because the image also needs
# dataset/ for the one-off catalogue seed:
#   docker build -t twiggy-genie .
#
# Configuration is entirely environment driven (app/core/config.py). The deployment must
# set every variable below; the values in this file are only the production defaults that
# match a single container on a platform proxy.
#
#   APP_ENV=production            selects the production validators in config.py
#   DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:5432/DB
#                                 must end up with the postgresql+psycopg:// scheme (the app
#                                 rejects postgres:// and postgresql:// so the async engine
#                                 and the seed script use the same psycopg 3 driver). A
#                                 platform that hands out the plain postgresql:// string,
#                                 as a database created from the same blueprint does, is
#                                 rewritten by the entrypoint below before Settings reads it.
#   TEST_DATABASE_URL=...         required by Settings even in production; a static value is
#                                 fine because nothing but the test and eval runners read it
#   JWT_SECRET=<32+ random chars> generate one; APP_ENV=production rejects the
#                                 .env.example placeholder, so a deploy cannot start with it
#   GEMINI_API_KEY=<secret>       the owner's own key, supplied as a platform secret and
#                                 never committed or baked into the image
#   LLM_PROVIDER=gemini           one provider switch for the whole agent
#   LLM_MODEL=gemini-3.5-flash-lite
#                                 the id that answered a live tool call for this project;
#                                 confirm the id and the project limits in the provider
#                                 console before a live eval run
#   CHECKPOINTER=postgres         keeps a parked confirmation across restarts and deploys
#   AGENT_TOOL_TRANSPORT=mcp      the agent speaks the real /mcp endpoint over loopback, so
#                                 the assistant path and the evaluator path are one server
#   API_PORT=<same as PORT>       the loopback MCP URL is derived from API_PORT, so these
#                                 two values must match or the agent cannot reach its tools
#   CORS_ORIGINS=https://<spa>    comma separated browser origins; the deployed SPA origin
#                                 is not localhost:5173, and an empty list blocks the UI
#   CHAT_ORDER_WATCH_SECONDS=45   live order tracking pushed into open chat streams (G3)
#   CLIENT_IP_HEADER=             name of a header the hosting edge OVERWRITES with the real
#                                 client address (true-client-ip on Render). Empty means no
#                                 header is believed and the rate limiter keys on the socket
#                                 peer. The header is read only while the direct peer is a
#                                 private address, so a container reached directly cannot use
#                                 it, and X-Forwarded-For is never believed from an untrusted
#                                 peer because platforms only append to it
#   TRUSTED_PROXY_IPS=            leave empty: the platform proxy has no published address to
#                                 list, and an empty list makes the app ignore
#                                 X-Forwarded-For entirely rather than risk a spoofed bucket
#   DATABASE_WAIT_ATTEMPTS=20     bounded wait for the database on a fresh deploy, in tries
#   DATABASE_WAIT_SECONDS=3       delay between those tries
#   RUN_MIGRATIONS=true           run "alembic upgrade head" before serving (idempotent)
#   SEED_CATALOGUE=true           re-apply the idempotent catalogue upsert on every boot, so
#                                 an edited price, allergen or description always lands; the
#                                 script verifies afterwards and fails the deploy on drift
FROM python:3.12-slim

# Why unbuffered: a platform log collector otherwise loses the tail of a crash. Why no
# bytecode: the container filesystem is read only for a non-root user and the code never
# changes inside a running image.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# A non-root account: nothing in the image needs root after the install below, and the
# platform proxy only ever talks to the port.
RUN groupadd --gid 10001 twiggy \
    && useradd --uid 10001 --gid twiggy --home-dir /app --shell /usr/sbin/nologin twiggy

# Why the backend working directory: alembic.ini locates its migrations with the relative
# path "alembic", seed.py resolves the dataset next to itself and app.main imports app, so
# the app's own directory is the only working directory that makes all three agree.
WORKDIR /app/backend

# dataset/ sits beside backend/ on purpose: DATASET_DIR defaults to ../dataset, which is
# what the eval runners read and what the seed script's own directory anchors on.
COPY --chown=twiggy:twiggy backend/ /app/backend/
COPY --chown=twiggy:twiggy dataset/ /app/dataset/

# constraints.txt pins every runtime package to the versions the test suite and the eval
# runs were measured against, so two builds of one commit cannot resolve differently. It also
# pins uvloop, which uvicorn[standard] installs on Linux only: the entrypoint runs
# --loop asyncio, so the pinned uvloop is never the served loop.
# Only runtime dependencies are installed: pytest and its plugins stay out of the image.
RUN python -m pip install --no-cache-dir -c /app/backend/constraints.txt /app/backend

# Why a second copy of one file instead of "RUN chmod": the executable bit has to survive a
# git checkout, and a COPY with --chmod sets it in a layer above the dependency install, so
# a change to the entrypoint never rebuilds the dependency tree.
COPY --chown=twiggy:twiggy --chmod=0755 backend/docker-entrypoint.sh /app/backend/docker-entrypoint.sh

# Numeric ids, because the image may run on a host that has no such user name.
USER 10001:10001

# PORT is what the platform proxy routes to; API_PORT is what the agent's loopback MCP
# client dials. They are set to the same value here so a deployment that only overrides
# PORT still starts, and render.yaml pins both explicitly.
ENV PORT=10000 \
    API_PORT=10000 \
    API_HOST=0.0.0.0 \
    APP_ENV=production \
    PYTHONPATH=/app/backend

EXPOSE 10000

# /health answers 200 only when the database round trip succeeds, so the platform's own
# health check and this one agree on what healthy means. urllib instead of curl: slim has
# no curl, and the interpreter is already there.
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '10000') + '/health', timeout=4).read()"]

ENTRYPOINT ["/app/backend/docker-entrypoint.sh"]
