#!/usr/bin/env python3
"""Run the whole of Conclave on one machine, as plain processes. Standard library only.

    python local/stack.py up        # migrate, seed, start everything, wait until healthy
    python local/stack.py status
    python local/stack.py down
    python local/stack.py logs edge

Needs: Postgres 16 with pgvector on CONCLAVE_PG (default postgresql://postgres@localhost:5432, trust auth), the
`temporal` CLI, uv, Node 22.18+ with pnpm, and the six repos side by side. `docker compose up postgres` starts a
suitable Postgres if you don't have one. State, logs and files go in conclave-platform/.conclave/.
"""

from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

PLATFORM = Path(__file__).resolve().parents[1]
ROOT = PLATFORM.parent
STATE = PLATFORM / ".conclave"
LOGS = STATE / "logs"
PIDS = STATE / "pids.json"
OBS_PID = STATE / "obs.pid"
OBS_PORT = int(os.environ.get("CONCLAVE_OBS_PORT", "8090"))
OBS_HOST = os.environ.get("CONCLAVE_OBS_HOST", "127.0.0.1")
PG = os.environ.get("CONCLAVE_PG", "postgresql://postgres@localhost:5432").rstrip("/")
TOKEN = "dev-service-token"


def _as(role: str, db: str) -> str:
    """The same Postgres as `CONCLAVE_PG`, signed in as the limited role the service has in production."""
    scheme, _, rest = PG.partition("://")
    return f"{scheme}://{role}@{rest.rpartition('@')[2]}/{db}"


BASE_ENV = {
    "CONCLAVE_SERVICE_AUTH": "static",
    "CONCLAVE_SERVICE_TOKEN": TOKEN,
    "CONCLAVE_APP_DB_URL": f"{PG}/conclave_app",
    "CONCLAVE_BROKER_KEY_FILE": str(STATE / "broker-es256.pem"),
    "CONCLAVE_SESSION_URL": "http://localhost:8101",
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
    "CONCLAVE_EDGE_DEV_AUTH_OK": "1",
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
            "CONCLAVE_SLACK_BOT_TOKEN",
            "CONCLAVE_SLACK_SIGNING_SECRET",
            "CONCLAVE_TEAMS_APP_ID",
            "CONCLAVE_TEAMS_APP_PASSWORD",
            "CONCLAVE_TEAMS_TENANT_ID",
            "CONCLAVE_TEAMS_BOT_NAME",
        )
        if os.environ.get(k)
    },
}

# name, repo, command, extra env, health check
SERVICES: list[tuple[str, str, list[str], dict[str, str], str]] = [
    ("temporal", "conclave-platform", ["temporal", "server", "start-dev", "--headless", "--port", "7233", "--ui-port", "8233",
                                    "--db-filename", str(STATE / "temporal.db"), "--log-level", "error"], {}, "tcp:7233"),
    ("session", "conclave-core", ["uv", "run", "--no-sync", "uvicorn", "session_svc.app:app", "--port", "8101"], {}, "http://localhost:8101/healthz"),
    ("policy", "conclave-core", ["uv", "run", "--no-sync", "uvicorn", "policy_svc.app:app", "--port", "8102"], {}, "http://localhost:8102/healthz"),
    ("broker", "conclave-core", ["uv", "run", "--no-sync", "uvicorn", "broker_svc.app:app", "--port", "8103"], {}, "http://localhost:8103/healthz"),
    ("crm-mock", "conclave-data", ["uv", "run", "--no-sync", "crm-mock"], {"PORT": "8290"}, "http://localhost:8290/healthz"),
    ("store1", "conclave-data", ["uv", "run", "--no-sync", "store1-mcp"], {"PORT": "8201"}, "http://localhost:8201/healthz"),
    ("docs", "conclave-data", ["uv", "run", "--no-sync", "docs-mcp"], {"PORT": "8202"}, "http://localhost:8202/healthz"),
    ("crm", "conclave-data", ["uv", "run", "--no-sync", "crm-mcp"], {"PORT": "8203"}, "http://localhost:8203/healthz"),
    ("actions", "conclave-data", ["uv", "run", "--no-sync", "actions-mcp"], {"PORT": "8204"}, "http://localhost:8204/healthz"),
    ("relay", "conclave-data", ["uv", "run", "--no-sync", "actions-relay", "--interval", "1"], {}, ""),
    ("sandbox", "conclave-sandbox", ["uv", "run", "--no-sync", "sandbox-mcp"],
     {"PORT": "8301", "CONCLAVE_SANDBOX_BACKEND": os.environ.get("CONCLAVE_SANDBOX_BACKEND", "local")},
     "http://localhost:8301/healthz"),
    ("agents-worker", "conclave-agents", ["node", "services/worker/src/main.ts"], {"CONCLAVE_WORKER_HEALTH_PORT": "8402"}, "http://localhost:8402/readyz"),
    ("agents-api", "conclave-agents", ["node", "services/api/src/main.ts"], {"PORT": "8401"}, "http://localhost:8401/healthz"),
    ("edge", "conclave-edge", ["uv", "run", "--no-sync", "edge-api"], {"PORT": "8080"}, "http://localhost:8080/healthz"),
    ("chat-adapter", "conclave-edge", ["uv", "run", "--no-sync", "chat-adapter"], {"PORT": "8085"}, "http://localhost:8085/healthz"),
]
_CHAT_ENABLED = bool(
    (os.environ.get("CONCLAVE_SLACK_BOT_TOKEN") and os.environ.get("CONCLAVE_SLACK_SIGNING_SECRET"))
    or (os.environ.get("CONCLAVE_TEAMS_APP_ID") and os.environ.get("CONCLAVE_TEAMS_APP_PASSWORD"))
)
STAGES = [["temporal", "session", "policy", "broker"], ["crm-mock", "store1", "docs", "crm", "actions", "relay", "sandbox"],
          ["agents-worker", "agents-api", "edge", *(["chat-adapter"] if _CHAT_ENABLED else [])]]


def env(extra: dict[str, str] | None = None) -> dict[str, str]:
    e = {k: v for k, v in os.environ.items() if not k.startswith("VIRTUAL_ENV")}
    e.update(BASE_ENV)
    if "OTEL_EXPORTER_OTLP_ENDPOINT" not in e and healthy(f"http://127.0.0.1:{OBS_PORT}/healthz"):
        e["OTEL_EXPORTER_OTLP_ENDPOINT"] = f"http://127.0.0.1:{OBS_PORT}"
    e.update(extra or {})
    return e


def run(repo: str, cmd: list[str], extra: dict[str, str] | None = None) -> None:
    print(f"  {repo}$ {' '.join(cmd)}")
    subprocess.run(cmd, cwd=ROOT / repo, env=env(extra), check=True)


def healthy(check: str) -> bool:
    if not check:
        return True
    try:
        if check.startswith("tcp:"):
            with socket.create_connection(("localhost", int(check[4:])), timeout=1):
                return True
        with urllib.request.urlopen(check, timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


def pids() -> dict[str, int]:
    return json.loads(PIDS.read_text()) if PIDS.exists() else {}


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def start(name: str) -> None:
    _, repo, cmd, extra, _ = next(s for s in SERVICES if s[0] == name)
    current = pids()
    if name in current and alive(current[name]):
        return
    LOGS.mkdir(parents=True, exist_ok=True)
    log = (LOGS / f"{name}.log").open("ab")
    proc = subprocess.Popen(cmd, cwd=ROOT / repo, env=env(extra), stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    current[name] = proc.pid
    PIDS.write_text(json.dumps(current, indent=2))


def wait(names: list[str], timeout: float = 120) -> None:
    deadline = time.time() + timeout
    for name in names:
        check = next(s for s in SERVICES if s[0] == name)[4]
        while not healthy(check):
            if not alive(pids().get(name, 0)):
                sys.exit(f"{name} exited; see {LOGS / (name + '.log')}")
            if time.time() > deadline:
                sys.exit(f"{name} did not become healthy; see {LOGS / (name + '.log')}")
            time.sleep(0.5)
        print(f"  ✓ {name}")


def createdb(name: str) -> None:
    import shutil

    psql = shutil.which("psql")
    if not psql:
        sys.exit("psql is needed to create databases")
    exists = subprocess.run([psql, f"{PG}/postgres", "-Atc", f"select 1 from pg_database where datname = '{name}'"],
                            capture_output=True, text=True, check=True).stdout.strip()
    if not exists:
        subprocess.run([psql, f"{PG}/postgres", "-qc", f'create database "{name}"'], check=True)


def up() -> None:
    STATE.mkdir(exist_ok=True)
    print("databases and migrations")
    for db in ["conclave_app", "conclave_agents", "conclave_sandbox"]:
        createdb(db)
    run("conclave-core", ["uv", "run", "--no-sync", "conclave-db", "migrate"])
    run("conclave-sandbox", ["uv", "run", "--no-sync", "conclave-store-migrate", "sandbox_mcp", "--url", f"{PG}/conclave_sandbox"])
    web = ROOT / "conclave-edge" / "web"
    dist_index = web / "dist" / "browser" / "index.html"
    src_mtime = max(
        (p.stat().st_mtime for p in (web / "src").rglob("*") if p.is_file()),
        default=0.0,
    )
    pkg_mtime = (web / "package.json").stat().st_mtime if (web / "package.json").exists() else 0.0
    needs_build = not dist_index.exists() or dist_index.stat().st_mtime < max(src_mtime, pkg_mtime)
    if needs_build:
        print("building the web app")
        if not (web / "node_modules").exists():
            run("conclave-edge/web", ["pnpm", "install", "--frozen-lockfile"])
        run("conclave-edge/web", ["pnpm", "build"])
    for i, stage in enumerate(STAGES):
        print(f"stage {i + 1}: {', '.join(stage)}")
        for name in stage:
            start(name)
        wait(stage)
        if i == 0:
            print("seeding the demo firm")
            run("conclave-data", ["uv", "run", "--no-sync", "conclave-seed"])
    print("\nConclave is up: http://localhost:8080  (Temporal UI: http://localhost:8233)")


def down() -> None:
    for name, pid in reversed(list(pids().items())):
        if alive(pid):
            try:
                os.killpg(pid, signal.SIGTERM)
            except OSError:
                pass
            print(f"  stopped {name}")
    PIDS.unlink(missing_ok=True)


def obs_pid() -> int | None:
    if not OBS_PID.exists():
        return None
    try:
        return int(OBS_PID.read_text().strip())
    except ValueError:
        return None


def obs_up() -> None:
    STATE.mkdir(exist_ok=True)
    LOGS.mkdir(parents=True, exist_ok=True)
    pid = obs_pid()
    health_url = f"http://127.0.0.1:{OBS_PORT}/healthz"
    if pid and alive(pid) and healthy(health_url):
        print(f"Conclave Observatory is already running (pid {pid}): http://{OBS_HOST}:{OBS_PORT}")
        return
    log = (LOGS / "observability.log").open("ab")
    cmd = [
        "uv",
        "run",
        "--group",
        "obs",
        "--no-sync",
        "python",
        "-m",
        "observability.server",
        "--host",
        OBS_HOST,
        "--port",
        str(OBS_PORT),
    ]
    proc = subprocess.Popen(
        cmd,
        cwd=PLATFORM,
        env=env({"CONCLAVE_OBS_PORT": str(OBS_PORT), "CONCLAVE_OBS_HOST": OBS_HOST}),
        stdout=log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    OBS_PID.write_text(f"{proc.pid}\n")
    deadline = time.time() + 20
    while not healthy(health_url):
        if not alive(proc.pid):
            sys.exit(f"observability exited; see {LOGS / 'observability.log'}")
        if time.time() > deadline:
            sys.exit(f"observability did not become healthy; see {LOGS / 'observability.log'}")
        time.sleep(0.25)
    print(f"Conclave Observatory is up (pid {proc.pid}): http://{OBS_HOST}:{OBS_PORT}")


def obs_down() -> None:
    pid = obs_pid()
    if pid and alive(pid):
        try:
            os.killpg(pid, signal.SIGTERM)
        except OSError:
            pass
        print(f"  stopped observability (pid {pid})")
    OBS_PID.unlink(missing_ok=True)


def obs_status() -> None:
    pid = obs_pid()
    health_url = f"http://127.0.0.1:{OBS_PORT}/healthz"
    state = "healthy" if pid and alive(pid) and healthy(health_url) else ("running" if pid and alive(pid) else "stopped")
    print(f"  {'observability':14} {state}  (http://{OBS_HOST}:{OBS_PORT})")


def status() -> None:
    for name, *_rest, check in SERVICES:
        pid = pids().get(name)
        state = "healthy" if pid and alive(pid) and healthy(check) else ("running" if pid and alive(pid) else "stopped")
        print(f"  {name:14} {state}")
    obs_status()


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "up":
        up()
    elif cmd == "down":
        down()
    elif cmd == "obs-up":
        obs_up()
    elif cmd == "obs-down":
        obs_down()
    elif cmd == "obs-status":
        obs_status()
    elif cmd == "logs":
        print((LOGS / f"{sys.argv[2]}.log").read_text()[-20000:])
    else:
        status()
