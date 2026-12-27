"""Packaging contract: the evals report must reach the deployment image.

/api/status reads backend/evals/RESULTS_LAYER2.md at runtime to render the
"last eval run" row. The Docker build copies backend/ into the image, so a
.dockerignore pattern matching that file silently drops the row in production
while every checkout-based test still passes. These checks pin the contract so
the mistake cannot come back.
"""

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCKERIGNORE = REPO_ROOT / ".dockerignore"
DOCKERFILE = REPO_ROOT / "Dockerfile"
RESULTS_REL = "backend/evals/RESULTS_LAYER2.md"


def _patterns() -> list[str]:
    lines = DOCKERIGNORE.read_text(encoding="utf-8").splitlines()
    return [
        line.strip()
        for line in lines
        if line.strip() and not line.lstrip().startswith("#")
    ]


def test_results_file_is_not_excluded_exactly() -> None:
    assert RESULTS_REL not in _patterns()


def test_no_directory_pattern_swallows_the_results_file() -> None:
    for pattern in _patterns():
        normalized = pattern.lstrip("/").rstrip("/")
        if not normalized or "*" in normalized:
            continue
        assert not (RESULTS_REL + "/").startswith(normalized + "/"), (
            f".dockerignore pattern {pattern!r} excludes {RESULTS_REL}"
        )


def test_dockerfile_copies_backend_into_the_image() -> None:
    text = DOCKERFILE.read_text(encoding="utf-8")
    assert re.search(r"^COPY .*backend/\s+\S*/app/backend/?\s*$", text, re.M), (
        "Dockerfile must COPY backend/ into /app/backend for the status "
        "endpoint to find evals/RESULTS_LAYER2.md at runtime"
    )
