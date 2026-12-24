"""Configuration, paths, service topology, and secret-scrubbing utilities for Observatory."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PLATFORM_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = PLATFORM_DIR.parent
STATE_DIR = Path(os.environ.get("CONCLAVE_STATE_DIR", str(PLATFORM_DIR / ".conclave"))).resolve()
LOGS_DIR = STATE_DIR / "logs"
AUDIT_DIR = STATE_DIR / "audit"
HARNESS_DIR = STATE_DIR / "harness"
SANDBOX_DIR = STATE_DIR / "sandboxes"
ARTIFACTS_DIR = STATE_DIR / "artifacts"
MAILBOX_FILE = STATE_DIR / "mailbox.jsonl"
PIDS_FILE = STATE_DIR / "pids.json"
OBS_DATA_DIR = STATE_DIR / "observability"
TRACES_DB_PATH = OBS_DATA_DIR / "traces.db"

# `stack.py obs-up` passes a login that can only read. Started by hand without it, the SQL box stays closed.
PG_BASE = (
    os.environ.get("CONCLAVE_OBS_PG") or os.environ.get("CONCLAVE_PG") or "postgresql://postgres@localhost:5432"
).rstrip("/")
TEMPORAL_ADDRESS = os.environ.get("TEMPORAL_ADDRESS", "localhost:7233")
OBS_HOST = os.environ.get("CONCLAVE_OBS_HOST", "127.0.0.1")
OBS_PORT = int(os.environ.get("CONCLAVE_OBS_PORT", "8090"))

CONCLAVE_DATABASES = (
    "conclave_app",
    "conclave_agents",
    "conclave_sandbox",
    "conclave_store1",
    "conclave_docs",
    "conclave_actions",
)


@dataclass(frozen=True)
class ServiceSpec:
    name: str
    plane: str
    repo: str
    port: int | None
    health_url: str | None
    description: str


SERVICE_SPECS: tuple[ServiceSpec, ...] = (
    ServiceSpec("edge", "Entry & Edge", "conclave-edge", 8080, "http://127.0.0.1:8080/healthz",
                "Angular SPA, Edge HTTP/SSE/WS API, Teams & Slack bridge"),
    ServiceSpec("session", "Control Plane", "conclave-core", 8101, "http://127.0.0.1:8101/healthz",
                "Spaces, epochs, tasks, approvals, citations, SCIM, WORM audit"),
    ServiceSpec("policy", "Control Plane", "conclave-core", 8102, "http://127.0.0.1:8102/healthz",
                "Cedar authorization, label intersections, outbound flow-checks"),
    ServiceSpec("broker", "Control Plane", "conclave-core", 8103, "http://127.0.0.1:8103/healthz",
                "5-min ES256 KMS-signed single-tool task token broker"),
    ServiceSpec("agents-api", "Durable Agents", "conclave-agents", 8401, "http://127.0.0.1:8401/healthz",
                "Workflow launcher, steering API, playbook schedule sync"),
    ServiceSpec("agents-worker", "Durable Agents", "conclave-agents", 8402, "http://127.0.0.1:8402/readyz",
                "Pi Durable harness executor & Temporal activity worker"),
    ServiceSpec("temporal", "Durable Agents", "conclave-platform", 7233, "tcp:7233",
                "Temporal workflow engine & durable scheduler"),
    ServiceSpec("store1", "Labeled Data", "conclave-data", 8201, "http://127.0.0.1:8201/healthz",
                "Structured SQL warehouse MCP with forced PostgreSQL RLS"),
    ServiceSpec("docs", "Labeled Data", "conclave-data", 8202, "http://127.0.0.1:8202/healthz",
                "pgvector Markdown, PDF & Office semantic search MCP"),
    ServiceSpec("crm", "Labeled Data", "conclave-data", 8203, "http://127.0.0.1:8203/healthz",
                "Per-user ACL client notes MCP"),
    ServiceSpec("crm-mock", "Labeled Data", "conclave-data", 8290, "http://127.0.0.1:8290/healthz",
                "Backing CRM REST API mock"),
    ServiceSpec("actions", "Labeled Data", "conclave-data", 8204, "http://127.0.0.1:8204/healthz",
                "Flow-checked outbound actions MCP & outbox enqueue"),
    ServiceSpec("relay", "Labeled Data", "conclave-data", None, None,
                "Outbox relay polling queued approved deliveries"),
    ServiceSpec("sandbox", "Isolated Sandbox", "conclave-sandbox", 8301, "http://127.0.0.1:8301/healthz",
                "Python + Extend-HQ Office execution sandbox MCP & reaper"),
)

SERVICE_BY_NAME = {s.name: s for s in SERVICE_SPECS}

SENSITIVE_KEY_RE = re.compile(
    r"(ciphertext|nonce|signing_secret|api_key|secret_key|control_key|password|private_key|broker_key|codec_key)",
    re.IGNORECASE,
)
SECRET_VALUE_RE = re.compile(
    r"(Bearer\s+[A-Za-z0-9._\-]{16,}|sk-or-v1-[A-Za-z0-9]{12,}|-----BEGIN [A-Z ]+PRIVATE KEY-----[\s\S]*?-----END [A-Z ]+PRIVATE KEY-----)"
)


def scrub_text(text: str) -> str:
    return SECRET_VALUE_RE.sub("[REDACTED]", text)


def scrub_obj(obj: Any, key_hint: str = "") -> Any:
    if key_hint and SENSITIVE_KEY_RE.search(key_hint):
        return "[REDACTED]"
    if isinstance(obj, dict):
        return {k: scrub_obj(v, str(k)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [scrub_obj(v) for v in obj]
    if isinstance(obj, (bytes, bytearray, memoryview)):
        return f"<bytes:{len(obj)}>"
    if isinstance(obj, str):
        return scrub_text(obj)
    return obj


def safe_resolve_under(base: Path, rel: str) -> Path:
    base_resolved = base.resolve()
    target = (base_resolved / rel.lstrip("/")).resolve()
    if not target.is_relative_to(base_resolved):
        raise ValueError("path escapes allowed root")
    return target
