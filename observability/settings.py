"""Conclave unified diagnostic & trace investigation CLI.

Correlates W3C ``trace_id`` across OTLP/Tempo spans, structured JSON service logs, PostgreSQL entities/audit
trails, Pi Durable harness transcripts, and sandbox workspaces into one causal timeline for humans and AI.
"""

from __future__ import annotations

import os
from pathlib import Path

PLATFORM_DIR = Path(__file__).resolve().parents[1]


STATE_DIR = Path(os.environ.get("CONCLAVE_STATE_DIR", str(PLATFORM_DIR / ".conclave"))).resolve()


AUDIT_DIR = STATE_DIR / "audit"


HARNESS_DIR = STATE_DIR / "harness"


SANDBOX_DIR = STATE_DIR / "sandboxes"


LOGS_DIR = STATE_DIR / "logs"


OBS_PORT = int(os.environ.get("CONCLAVE_OBS_PORT", "3000"))


def _default_observer_pg() -> str:
    if os.environ.get("CONCLAVE_OBS_PG"):
        return os.environ["CONCLAVE_OBS_PG"].rstrip("/")
    base = os.environ.get("CONCLAVE_PG", "postgresql://postgres@localhost:5432").rstrip("/")
    scheme, _, rest = base.partition("://")
    return f"{scheme}://conclave_observer@{rest.rpartition('@')[2]}"


PG_BASE = _default_observer_pg()


CONCLAVE_DATABASES = (
    "conclave_app",
    "conclave_agents",
    "conclave_sandbox",
    "conclave_store1",
    "conclave_docs",
    "conclave_actions",
)
