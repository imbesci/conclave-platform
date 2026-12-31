"""Keeps these tests away from a stack people are using, and gives them the local stack's service token."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

STATE = Path(__file__).resolve().parents[1] / ".conclave"
EDGE = os.environ.get("CONCLAVE_EDGE", "http://localhost:8080")

if (STATE / "service-token").exists():
    os.environ.setdefault("CONCLAVE_SERVICE_TOKEN", (STATE / "service-token").read_text().strip())


def allowed(edge: str, state: Path) -> bool:
    """Whether the stack at `edge` was started for tests (`make up-e2e`), or the caller vouches for it."""
    marker = state / "e2e-ok"
    return os.environ.get("CONCLAVE_E2E_OK") == "1" or (
        marker.exists() and marker.read_text().strip() == edge
    )


def pytest_sessionstart(session: pytest.Session) -> None:
    if not session.config.option.collectonly and not allowed(EDGE, STATE):
        pytest.exit(
            "These tests cancel running tasks and freeze outgoing actions for everyone on the stack for a moment. "
            "Start one for tests with `make up-e2e`, or set CONCLAVE_E2E_OK=1 if nobody else is using this one.",
            returncode=2,
        )
