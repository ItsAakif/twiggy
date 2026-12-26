"""Pins on the deployment artefacts that no runtime test can reach.

Why these assertions: the Dockerfile, the entrypoint and the blueprint are only exercised by
a real deploy, so a regression in them (a wildcard proxy trust, a truncating seed, a required
value that does not exist yet on a fresh account) would be invisible to the suite until the
evaluator's first request. Each pin below names the failure it prevents.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
import yaml

from app.core.config import REQUIRED_DB_URL_PREFIX, PLACEHOLDER_JWT_SECRET, Settings

REPO_ROOT = Path(__file__).resolve().parents[2]
NEWLINE = chr(10)
DOCKERFILE = REPO_ROOT / "Dockerfile"
ENTRYPOINT = REPO_ROOT / "backend" / "docker-entrypoint.sh"
BLUEPRINT = REPO_ROOT / "render.yaml"
CONSTRAINTS = REPO_ROOT / "backend" / "constraints.txt"
DOCKERIGNORE = REPO_ROOT / ".dockerignore"


def blueprint() -> dict:
    return yaml.safe_load(BLUEPRINT.read_text(encoding="utf-8"))


def service_env() -> list[dict]:
    return blueprint()["services"][0]["envVars"]


def env_entry(key: str) -> dict:
    return next(entry for entry in service_env() if entry["key"] == key)


def test_blueprint_resolves_the_database_it_creates() -> None:
    """A fresh account has nothing to paste, so the URL must come from the blueprint itself.

    Why: DATABASE_URL and TEST_DATABASE_URL used to be sync:false prompts while the same
    blueprint created twiggy-db, so the documented one-pass deploy asked for a value that
    could not exist yet.
    """
    entry = env_entry("DATABASE_URL")
    assert entry["fromDatabase"] == {"name": "twiggy-db", "property": "connectionString"}
    assert blueprint()["databases"][0]["name"] == "twiggy-db"
    assert "sync" not in entry


def test_test_database_url_has_a_static_value_with_the_required_scheme() -> None:
    """Settings validates this field in production even though nothing connects to it."""
    entry = env_entry("TEST_DATABASE_URL")
    assert "sync" not in entry
    assert entry["value"].startswith(REQUIRED_DB_URL_PREFIX)


def test_every_blueprint_key_is_a_settings_field_or_deployment_only() -> None:
    """A misspelt variable is silently ignored by pydantic-settings, so names are pinned."""
    fields = {name.upper() for name in Settings.model_fields}
    deployment_only = {"PORT", "RUN_MIGRATIONS", "SEED_CATALOGUE"}
    unknown = [
        entry["key"] for entry in service_env() if entry["key"] not in fields | deployment_only
    ]
    assert unknown == []


def test_no_blueprint_prompt_blocks_the_first_deploy() -> None:
    """Only the provider secret may be prompted; everything else has a value in the file."""
    prompted = [entry["key"] for entry in service_env() if entry.get("sync") is False]
    assert prompted == ["GEMINI_API_KEY"]


def test_jwt_secret_is_generated_and_never_the_example_placeholder() -> None:
    """Production rejects the placeholder, and a short secret fails startup."""
    entry = env_entry("JWT_SECRET")
    assert entry["generateValue"] is True
    assert "value" not in entry
    assert entry.get("value") != PLACEHOLDER_JWT_SECRET


def test_edge_client_address_header_is_configured() -> None:
    """The limiter key must come from the header the platform edge overwrites."""
    assert env_entry("CLIENT_IP_HEADER")["value"] == "true-client-ip"
    assert Settings().client_ip_header == ""


def test_entrypoint_trusts_loopback_only_for_forwarded_headers() -> None:
    """A wildcard allow list hands request.client, and so the limiter bucket, to the client."""
    text = ENTRYPOINT.read_text(encoding="utf-8")
    assert '--forwarded-allow-ips="127.0.0.1"' in text
    assert '--forwarded-allow-ips="*"' not in text


def executable_lines() -> list[str]:
    """Entrypoint lines that run something, with comments and blanks dropped.

    Why: the comments explain why truncating and verify-first are gone, so only the commands
    themselves can be asserted against.
    """
    return [
        line.strip()
        for line in ENTRYPOINT.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def test_entrypoint_never_truncates_the_catalogue() -> None:
    """A truncate cascades into carts and orders by design."""
    assert [line for line in executable_lines() if "--truncate" in line] == []


def test_entrypoint_upserts_the_catalogue_instead_of_verifying_first() -> None:
    """Aggregate verification would skip a dataset edit that keeps the row counts."""
    seed_lines = [line for line in executable_lines() if "dataset/seed.py" in line]
    assert seed_lines
    assert all("--verify-only" not in line for line in seed_lines)
    assert all("--truncate" not in line for line in seed_lines)


def _rewrite_block() -> str:
    """Extract the scheme-rewrite case statement from the entrypoint, verbatim."""
    text = ENTRYPOINT.read_text(encoding="utf-8")
    start = text.index('case "${DATABASE_URL:-}" in')
    end = text.index("esac", start) + len("esac")
    return text[start:end]


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("postgresql://user:pw@host:5432/db", "postgresql+psycopg://user:pw@host:5432/db"),
        ("postgres://user:pw@host:5432/db", "postgresql+psycopg://user:pw@host:5432/db"),
        ("postgresql+psycopg://user:pw@host:5432/db", "postgresql+psycopg://user:pw@host:5432/db"),
        ("mysql://user:pw@host/db", "mysql://user:pw@host/db"),
        ("", ""),
    ],
)
def test_scheme_rewrite_block_turns_platform_urls_into_the_psycopg_scheme(
    tmp_path: Path, given: str, expected: str
) -> None:
    """The rewrite is what lets a rendered connection string pass Settings validation.

    Why run it: the block is shell, so the only honest check is running it in a shell with
    the same three cases a platform can hand over, plus a value it must leave alone.
    """
    script = tmp_path / "rewrite.sh"
    script.write_text(
        "set -eu\n"
        f"{_rewrite_block()}\n"
        'printf "%s" "$DATABASE_URL"\n',
        encoding="utf-8",
    )
    result = subprocess.run(
        ["sh", str(script)],
        env={"DATABASE_URL": given or "", "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == expected


def test_dockerfile_never_copies_the_environment_file() -> None:
    """backend/.env holds the owner's provider key and an image is distributable."""
    dockerfile = DOCKERFILE.read_text(encoding="utf-8")
    assert ".env" not in [
        part.strip() for line in dockerfile.splitlines() if line.startswith("COPY")
        for part in line.replace("COPY", "", 1).split()
    ]
    dockerignore = DOCKERIGNORE.read_text(encoding="utf-8")
    assert ".env" in dockerignore.split("\n")
    assert "**/.env" in dockerignore.split("\n")


def test_runtime_pins_cover_uvicorn_and_its_linux_only_event_loop() -> None:
    """uvicorn[standard] installs uvloop on Linux, so an unpinned build could drift."""
    pins = {
        line.split("==")[0]: line.split("==")[1]
        for line in CONSTRAINTS.read_text(encoding="utf-8").splitlines()
        if "==" in line and not line.startswith("#")
    }
    assert "uvicorn" in pins
    assert "uvloop" in pins


def _guard_block() -> str:
    """Extract the scheme guard case statement, which follows the rewrite verbatim.

    Why the search is for an unindented "esac": the guard contains a nested case for the
    scheme token, so a naive first match would cut the block in half.
    """
    text = ENTRYPOINT.read_text(encoding="utf-8")
    marker = "# Why this guard exists"
    start = text.index(marker)
    case = text.index('case "${DATABASE_URL:-}" in', start)
    end = text.index(NEWLINE + "esac", case) + len(NEWLINE + "esac")
    return text[case:end]


def _run_guard(tmp_path: Path, given: str, *, with_rewrite: bool = True) -> Any:
    """Run the rewrite and guard blocks in a shell, exactly as the container runs them."""
    parts = ["set -eu"]
    if with_rewrite:
        parts.append(_rewrite_block())
    parts.append(_guard_block())
    parts.append('printf "GUARD_PASSED:%s" "$DATABASE_URL"')
    script = tmp_path / "guard.sh"
    script.write_text("\n".join(parts) + "\n", encoding="utf-8")
    return subprocess.run(
        ["sh", str(script)],
        env={"DATABASE_URL": given, "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_scheme_guard_rejects_an_unsupported_scheme_before_any_wait(
    tmp_path: Path,
) -> None:
    """A wrong scheme must fail naming both schemes, not with a connection complaint.

    Why: the bootstrap waits for a database before Settings ever validates the URL, so an
    unsupported scheme used to surface as "database refused a connection" and sent the
    operator looking at the host, the password and the firewall. The rejected token is named
    so a typo is visible in one line, and the password never is, because a connection string
    is not something to write into a log.
    """
    result = _run_guard(tmp_path, "mysql://user:pw@host/db")

    assert result.returncode == 1
    assert "unsupported scheme" in result.stderr
    assert "'mysql'" in result.stderr
    assert "postgresql+psycopg://" in result.stderr
    assert "user:pw" not in result.stderr
    assert "GUARD_PASSED" not in result.stdout


@pytest.mark.parametrize(
    "given",
    [
        "user:pw@host/db",
        # Bare values are the case punctuation cannot save: they pass any character set and
        # length test, so only requiring the delimiter keeps them out of the log.
        "hunter2",
        "password",
        "averylongsinglewordpastedsintothedatabaseurl",
    ],
)
def test_the_scheme_guard_never_echoes_a_value_without_a_scheme(
    tmp_path: Path, given: str
) -> None:
    """A value with no "://" is not a URL, so nothing of it may reach the log.

    Why: DATABASE_URL can hold the password, and the guard's own message is the one place a
    rejected value is described. Printing it would leak the credential into the platform's log
    stream, which is harder to withdraw than a failed deploy, and a bare value has no
    diagnostic value to trade against that risk.
    """
    result = _run_guard(tmp_path, given)

    assert result.returncode == 1
    assert "unsupported scheme" in result.stderr
    assert given not in result.stderr
    assert "user:pw" not in result.stderr
    assert "@host" not in result.stderr
    # The message still tells the operator what to do instead.
    assert "postgresql+psycopg://" in result.stderr


@pytest.mark.parametrize(
    "given",
    [
        "postgresql+psycopg://user:pw@host:5432/db",
        "postgresql://user:pw@host:5432/db",
        "postgres://user:pw@host:5432/db",
    ],
)
def test_the_scheme_guard_accepts_every_scheme_the_rewrite_supports(
    tmp_path: Path, given: str
) -> None:
    """The guard must not reject a URL the rewrite has just made valid."""
    result = _run_guard(tmp_path, given)

    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("GUARD_PASSED:postgresql+psycopg://")


def test_the_scheme_guard_leaves_an_empty_url_to_settings(tmp_path: Path) -> None:
    """An unset URL is Settings' required-field error, which names the variable itself."""
    result = _run_guard(tmp_path, "")

    assert result.returncode == 0, result.stderr
    assert result.stdout == "GUARD_PASSED:"


def test_the_scheme_guard_runs_before_the_database_wait() -> None:
    """Order is the whole point of the finding: the guard has to precede the wait loop."""
    text = ENTRYPOINT.read_text(encoding="utf-8")
    assert text.index("unsupported scheme") < text.index("wait_for_database")
