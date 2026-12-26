#!/bin/sh
# Container entrypoint: normalize the database URL, run the optional bootstrap, then start
# the app in the foreground.
#
# Why bootstrap here instead of a platform pre-deploy step: the deployment target in
# render.yaml is a free web service, which has no pre-deploy command and no shell to run an
# ad-hoc command in. Both bootstrap steps are idempotent, so running them on a boot is safe,
# and both are gated by an explicit environment variable so a platform that migrates out of
# band can leave them off.
set -eu

# Why rewrite the scheme: Settings requires the postgresql+psycopg:// scheme so the async
# engine and the seed script use one psycopg 3 driver, while the platform hands out the
# plain postgresql:// connection string for a database created from the same blueprint.
# Rewriting it here is what lets a fresh account deploy in one pass without pasting a URL
# that does not exist yet. Only the exact plain prefixes are touched, so a URL that already
# names psycopg passes through unchanged, and an unrelated value is left for Settings to
# reject with its own message instead of being silently mangled.
case "${DATABASE_URL:-}" in
    postgresql+psycopg://*) ;;
    postgresql://*) DATABASE_URL="postgresql+psycopg://${DATABASE_URL#postgresql://}" ;;
    postgres://*) DATABASE_URL="postgresql+psycopg://${DATABASE_URL#postgres://}" ;;
esac
export DATABASE_URL

# Why this guard exists: the bootstrap below waits for a database connection, and a URL with
# an unsupported scheme would fail every connection attempt and then report "database refused
# a connection", which sends the operator looking at the host, the password and the firewall
# instead of at the one thing that is wrong. Rejecting it here names the rejected scheme when
# there is one to name, names the accepted scheme, and stops before a single wait tick.
# Why the token and never the URL: a connection string carries the password, so only the part
# before "://" is ever considered. The delimiter is required first, because a value without it
# is not a scheme at all: a bare "hunter2" pasted into DATABASE_URL would otherwise pass every
# later check and be printed as if it were a scheme. Only then are the short-token and
# character-set checks applied, so an unparseable value prints nothing. Why an empty value is
# not rejected: an unset DATABASE_URL must still reach Settings, whose required-field error is
# the clearer message for that mistake.
case "${DATABASE_URL:-}" in
    postgresql+psycopg://*) ;;
    "")
        # Left for Settings: the required-field error names the variable too.
        ;;
    *)
        scheme=""
        case "${DATABASE_URL}" in
            *://*)
                candidate="${DATABASE_URL%%://*}"
                case "$candidate" in
                    ""|*[!A-Za-z0-9+.-]*) ;;
                    *)
                        if [ "${#candidate}" -le 20 ]; then
                            scheme="$candidate"
                        fi
                        ;;
                esac
                ;;
        esac
        detail=""
        if [ -n "$scheme" ]; then
            detail=" '$scheme'"
        fi
        echo "bootstrap: DATABASE_URL has an unsupported scheme${detail}; it must start with" \
            "postgresql+psycopg:// and cannot be waited for, so the container is stopping" >&2
        exit 1
        ;;
esac

# Why forward arguments before bootstrapping: `docker run IMAGE python -m evals...` and any
# other one-off must run what it was asked to run, not silently start the server (which is
# what an entrypoint that ignores its arguments does). The command still sees the normalized
# URL, and it deliberately skips the bootstrap steps below: a one-off should not migrate or
# reseed as a side effect of inspecting something.
if [ "$#" -gt 0 ]; then
    exec "$@"
fi

# Why wait for the database first: a database created by the same blueprint can still be
# starting when the web service boots, and the first alembic run would then fail and make a
# correct blueprint look broken. The wait is bounded so a genuinely unreachable database
# still fails the deploy in a readable way instead of hanging until the platform kills it.
wait_for_database() {
    attempts="${DATABASE_WAIT_ATTEMPTS:-20}"
    interval="${DATABASE_WAIT_SECONDS:-3}"
    dsn="postgresql://${DATABASE_URL#postgresql+psycopg://}"
    count=0
    while [ "$count" -lt "$attempts" ]; do
        # psycopg rather than a shell client: psycopg is already installed for the app and
        # the slim image carries no psql binary.
        if TWIGGY_DB_DSN="$dsn" python -c \
            'import os, psycopg; psycopg.connect(os.environ["TWIGGY_DB_DSN"], connect_timeout=5).close()' \
            2>/dev/null; then
            echo "bootstrap: database accepting connections"
            return 0
        fi
        count=$((count + 1))
        echo "bootstrap: database not ready (attempt $count of $attempts)" >&2
        sleep "$interval"
    done
    echo "bootstrap: database refused a connection after $attempts attempts" >&2
    return 1
}

if [ "${RUN_MIGRATIONS:-false}" = "true" ] || [ "${SEED_CATALOGUE:-false}" = "true" ]; then
    wait_for_database
fi

if [ "${RUN_MIGRATIONS:-false}" = "true" ]; then
    echo "bootstrap: applying migrations (alembic upgrade head)"
    alembic upgrade head
fi

if [ "${SEED_CATALOGUE:-false}" = "true" ]; then
    # Why the plain upsert on every boot instead of a verify-first check: seed.py's
    # verification compares counts and aggregates, so a dataset change that keeps 120
    # restaurants and 3000 dishes while editing a price, an allergen or a description would
    # look healthy and be skipped, leaving stale safety-critical data in a live deployment.
    # The upsert in seed.py is idempotent and never truncates, so re-applying it on each
    # boot costs a couple of seconds and always lands the dataset of the commit being
    # deployed. The script verifies after writing and exits non-zero on a mismatch or an
    # operational error, and set -e turns that into a failed deploy rather than a service
    # answering from stale data. No path here passes --truncate: a truncate cascades into
    # carts and orders by design.
    echo "bootstrap: upserting the catalogue from /app/dataset"
    python /app/dataset/seed.py
fi

# Why --loop asyncio: psycopg's async connection is written and tested against the asyncio
# selector loop, which is what the Windows development runs use and what the stdlib builds
# on Linux. uvicorn[standard] installs uvloop on Linux, so the pin in constraints.txt keeps
# the install reproducible, but nothing here selects it; this flag is what keeps the
# measured path the served path.
#
# Why one worker: the chat turn registry and the MCP session manager are per-process state.
# Two workers would let a client's retry land on a worker that never saw the turn. Scale
# with more instances only after moving that state to a shared store.
#
# Why --proxy-headers with a loopback allow list and never "*": uvicorn's proxy middleware
# replaces request.client with the leftmost X-Forwarded-For entry, and the platform only
# APPENDS to that header, so a wildcard allow list would let any client choose its own
# request.client value and therefore its own eval-token rate-limit bucket. Trusting loopback
# only keeps the rewrite available for a local sidecar and never for the platform proxy; the
# app reads the real client address from the edge-overwritten True-Client-IP header
# (CLIENT_IP_HEADER in render.yaml) and ignores X-Forwarded-For from an untrusted peer.
exec python -m uvicorn app.main:app \
    --host "${API_HOST:-0.0.0.0}" \
    --port "${PORT:-10000}" \
    --loop asyncio \
    --workers 1 \
    --proxy-headers \
    --forwarded-allow-ips="127.0.0.1" \
    --no-server-header
