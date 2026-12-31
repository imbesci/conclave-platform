from __future__ import annotations

import os

from local_stack.settings import STATE

SERVICES: list[tuple[str, str, list[str], dict[str, str], str]] = [
    (
        "temporal",
        "conclave-platform",
        [
            "temporal",
            "server",
            "start-dev",
            "--headless",
            "--port",
            "7233",
            "--ui-port",
            "8233",
            "--db-filename",
            str(STATE / "temporal.db"),
            "--log-level",
            "error",
        ],
        {},
        "tcp:7233",
    ),
    (
        "session",
        "conclave-core",
        ["uv", "run", "--no-sync", "uvicorn", "session_svc.app:app", "--port", "8101"],
        {"OTEL_SERVICE_NAME": "conclave-session"},
        "http://localhost:8101/healthz",
    ),
    (
        "policy",
        "conclave-core",
        ["uv", "run", "--no-sync", "uvicorn", "policy_svc.app:app", "--port", "8102"],
        {"OTEL_SERVICE_NAME": "conclave-policy"},
        "http://localhost:8102/healthz",
    ),
    (
        "broker",
        "conclave-core",
        ["uv", "run", "--no-sync", "uvicorn", "broker_svc.app:app", "--port", "8103"],
        {"OTEL_SERVICE_NAME": "conclave-broker"},
        "http://localhost:8103/healthz",
    ),
    (
        "crm-mock",
        "conclave-data",
        ["uv", "run", "--no-sync", "crm-mock"],
        {"PORT": "8290", "OTEL_SERVICE_NAME": "conclave-crm-mock"},
        "http://localhost:8290/healthz",
    ),
    (
        "store1",
        "conclave-data",
        ["uv", "run", "--no-sync", "store1-mcp"],
        {"PORT": "8201", "OTEL_SERVICE_NAME": "conclave-mcp-store1"},
        "http://localhost:8201/healthz",
    ),
    (
        "docs",
        "conclave-data",
        ["uv", "run", "--no-sync", "docs-mcp"],
        {"PORT": "8202", "OTEL_SERVICE_NAME": "conclave-mcp-docs"},
        "http://localhost:8202/healthz",
    ),
    (
        "crm",
        "conclave-data",
        ["uv", "run", "--no-sync", "crm-mcp"],
        {"PORT": "8203", "OTEL_SERVICE_NAME": "conclave-mcp-crm"},
        "http://localhost:8203/healthz",
    ),
    (
        "actions",
        "conclave-data",
        ["uv", "run", "--no-sync", "actions-mcp"],
        {"PORT": "8204", "OTEL_SERVICE_NAME": "conclave-mcp-actions"},
        "http://localhost:8204/healthz",
    ),
    (
        "relay",
        "conclave-data",
        ["uv", "run", "--no-sync", "actions-relay", "--interval", "1"],
        {"OTEL_SERVICE_NAME": "conclave-actions-relay"},
        "",
    ),
    (
        "sandbox",
        "conclave-sandbox",
        ["uv", "run", "--no-sync", "sandbox-mcp"],
        {
            "PORT": "8301",
            "OTEL_SERVICE_NAME": "conclave-sandbox-mcp",
            "CONCLAVE_SANDBOX_BACKEND": os.environ.get("CONCLAVE_SANDBOX_BACKEND", "local"),
        },
        "http://localhost:8301/healthz",
    ),
    (
        "agents-worker",
        "conclave-agents",
        ["node", "services/worker/src/main.ts"],
        {"CONCLAVE_WORKER_HEALTH_PORT": "8402", "OTEL_SERVICE_NAME": "conclave-agents-worker"},
        "http://localhost:8402/readyz",
    ),
    (
        "agents-api",
        "conclave-agents",
        ["node", "services/api/src/main.ts"],
        {"PORT": "8401", "OTEL_SERVICE_NAME": "conclave-agents-api"},
        "http://localhost:8401/healthz",
    ),
    (
        "edge",
        "conclave-edge",
        ["uv", "run", "--no-sync", "edge-api"],
        {"PORT": "8080", "OTEL_SERVICE_NAME": "conclave-edge-api"},
        "http://localhost:8080/healthz",
    ),
    (
        "chat-adapter",
        "conclave-edge",
        ["uv", "run", "--no-sync", "chat-adapter"],
        {"PORT": "8085", "OTEL_SERVICE_NAME": "conclave-chat-adapter"},
        "http://localhost:8085/healthz",
    ),
]


_CHAT_ENABLED = bool(
    os.environ.get("CONCLAVE_TEAMS_APP_ID") and os.environ.get("CONCLAVE_TEAMS_APP_PASSWORD")
)


STAGES = [
    ["temporal", "session", "policy", "broker"],
    ["crm-mock", "store1", "docs", "crm", "actions", "relay", "sandbox"],
    ["agents-worker", "agents-api", "edge", *(["chat-adapter"] if _CHAT_ENABLED else [])],
]
