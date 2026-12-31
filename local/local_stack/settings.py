from __future__ import annotations

import os
from pathlib import Path

PLATFORM = Path(__file__).resolve().parents[2]
ROOT = PLATFORM.parent
STATE = Path(os.environ.get("CONCLAVE_STATE_DIR", PLATFORM / ".conclave"))
LOGS = STATE / "logs"
PIDS = STATE / "pids.json"
OBS_COMPOSE = PLATFORM / "docker-compose.obs.yml"
OBS_PORT = int(os.environ.get("CONCLAVE_OBS_PORT", "3000"))
OTLP_PORT = int(os.environ.get("CONCLAVE_OTLP_PORT", "4318"))
OBS_UI_HOST = os.environ.get("CONCLAVE_OBS_UI_HOST", "127.0.0.1")
OBS_UI_PORT = int(os.environ.get("CONCLAVE_OBS_UI_PORT", "8095"))
OBS_UI_PID = STATE / "obs-ui.pid"
PG = os.environ.get("CONCLAVE_PG", "postgresql://postgres@localhost:5432").rstrip("/")
E2E_OK = STATE / "e2e-ok"
SEEDING = STATE / "seeding"
EDGE_URL = "http://localhost:8080"


def _as(role: str, db: str) -> str:
    """The same Postgres as `CONCLAVE_PG`, signed in as the limited role the service has in production."""
    scheme, _, rest = PG.partition("://")
    return f"{scheme}://{role}@{rest.rpartition('@')[2]}/{db}"


BASE_ENV = {
    "HOST": "127.0.0.1",
    "CONCLAVE_LOG_FORMAT": os.environ.get("CONCLAVE_LOG_FORMAT", "json"),
    "CONCLAVE_SERVICE_AUTH": "static",
    "CONCLAVE_SERVICE_TOKEN": os.environ.get("CONCLAVE_SERVICE_TOKEN", "local-dev-stack-token"),
    "CONCLAVE_APP_DB_URL": f"{PG}/conclave_app",
    "CONCLAVE_BROKER_KEY_FILE": str(STATE / "broker-es256.pem"),
    "CONCLAVE_SESSION_URL": "http://localhost:8101",
    "CONCLAVE_EDGE_URL": EDGE_URL,
    "CONCLAVE_POLICY_URL": "http://localhost:8102",
    "CONCLAVE_BROKER_URL": "http://localhost:8103",
    "CONCLAVE_BROKER_JWKS_URL": "http://localhost:8103/.well-known/jwks.json",
    "CONCLAVE_ARTIFACT_BASE": f"file://{STATE / 'artifacts'}",
    "CONCLAVE_AUDIT_BASE": f"file://{STATE / 'audit'}",
    "CONCLAVE_MAILBOX": str(STATE / "mailbox.jsonl"),
    "CONCLAVE_SANDBOX_ROOT": str(STATE / "sandboxes"),
    "CONCLAVE_HARNESS_DIR": str(STATE / "harness"),
    "CONCLAVE_TEMPORAL_CODEC_KEY_FILE": str(STATE / "temporal-codec.key"),
    "CONCLAVE_AGENTS_DB_URL": f"{PG}/conclave_agents",
    "CONCLAVE_AGENTS_URL": "http://localhost:8401",
    "CONCLAVE_STORE_ADMIN_URL": PG,
    "STORE1_URL": _as("conclave_mcp_reader", "conclave_store1"),
    "DOCS_URL": _as("conclave_mcp_reader", "conclave_docs"),
    "ACTIONS_URL": _as("conclave_actions_writer", "conclave_actions"),
    "SANDBOX_DB_URL": _as("conclave_sandbox_mcp", "conclave_sandbox"),
    "TEMPORAL_ADDRESS": "localhost:7233",
    "CONCLAVE_EDGE_AUTH": os.environ.get("CONCLAVE_EDGE_AUTH", "dev"),
    "CONCLAVE_EDGE_DEV_AUTH_OK": "1" if os.environ.get("CONCLAVE_EDGE_AUTH", "dev") == "dev" else "0",
    "CONCLAVE_WEB_DIR": str(ROOT / "conclave-edge" / "web" / "dist" / "browser"),
    "CONCLAVE_MODEL_PROVIDER": os.environ.get("CONCLAVE_MODEL_PROVIDER", "scripted"),
    **{
        k: os.environ[k]
        for k in (
            "CONCLAVE_MODEL_ID",
            "CONCLAVE_SPECIALIST_MODEL_ID",
            "OPENROUTER_API_KEY",
            "OPENROUTER_BASE_URL",
            "CONCLAVE_PUBLIC_URL",
            "CONCLAVE_VAPID_PRIVATE_KEY",
            "CONCLAVE_VAPID_SUBJECT",
            "CONCLAVE_PUSH_HOSTS",
            "CONCLAVE_EMAIL_FROM",
            "CONCLAVE_EMAIL_DOMAIN",
            "CONCLAVE_NOTIFY_EMAIL",
            "CONCLAVE_SMTP_HOST",
            "CONCLAVE_SMTP_PORT",
            "CONCLAVE_SMTP_USER",
            "CONCLAVE_SMTP_PASSWORD",
            "CONCLAVE_SMTP_TLS",
            "CONCLAVE_TEAMS_APP_ID",
            "CONCLAVE_TEAMS_APP_PASSWORD",
            "CONCLAVE_TEAMS_TENANT_ID",
            "CONCLAVE_TEAMS_BOT_NAME",
        )
        if os.environ.get(k)
    },
}
