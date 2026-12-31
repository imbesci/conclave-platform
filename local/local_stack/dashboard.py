from __future__ import annotations

import http.client
import json
import os
import signal
import subprocess
import sys
import time
import urllib.request

from local_stack.processes import alive
from local_stack.settings import LOGS, OBS_UI_HOST, OBS_UI_PID, OBS_UI_PORT, PLATFORM, ROOT, STATE


def obs_ui_healthy() -> bool:
    """Confirm the local Agent Plinko observability UI is answering /healthz on its port."""
    probe_host = "127.0.0.1" if OBS_UI_HOST in ("0.0.0.0", "::", "") else OBS_UI_HOST
    try:
        with urllib.request.urlopen(f"http://{probe_host}:{OBS_UI_PORT}/healthz", timeout=2) as r:
            if r.status != 200:
                return False
            data = json.loads(r.read(4096).decode("utf-8", errors="replace"))
            return (
                isinstance(data, dict) and data.get("ok") is True and data.get("service") == "conclave-obs-ui"
            )
    except (OSError, http.client.HTTPException, ValueError):
        return False


def _obs_ui_pid() -> int | None:
    if not OBS_UI_PID.exists():
        return None
    try:
        return int(OBS_UI_PID.read_text().strip())
    except ValueError:
        return None


def _load_stack_env(keys: tuple[str, ...]) -> dict[str, str]:
    """Read selected ``export KEY=VALUE`` entries from ``.conclave/stack.env`` when not set in os.environ."""
    env_file = STATE / "stack.env"
    if not env_file.is_file():
        return {}
    found: dict[str, str] = {}
    for raw in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, sep, val = line.partition("=")
        key = key.strip()
        if not sep or key not in keys or os.environ.get(key):
            continue
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        if val:
            found[key] = val
    return found


def obs_ui_up() -> None:
    STATE.mkdir(exist_ok=True)
    LOGS.mkdir(parents=True, exist_ok=True)
    pid = _obs_ui_pid()
    if pid and alive(pid) and obs_ui_healthy():
        print(f"Agent Plinko Observatory is already up: http://{OBS_UI_HOST}:{OBS_UI_PORT}")
        return
    if pid and alive(pid):
        try:
            os.killpg(pid, signal.SIGTERM)
        except OSError:
            pass
    log = (LOGS / "obs-ui.log").open("ab")
    obs_cwd = (
        ROOT / "conclave-platform"
        if (ROOT / "conclave-platform" / "observability" / "__main__.py").is_file()
        else PLATFORM
    )
    child_env = {k: v for k, v in os.environ.items() if not k.startswith("VIRTUAL_ENV")}
    child_env.update(
        _load_stack_env(
            (
                "CONCLAVE_OBS_ALLOWED_HOSTS",
                "CONCLAVE_OBS_TOKEN",
                "CONCLAVE_OBS_UI_HOST",
                "CONCLAVE_OBS_UI_PORT",
            )
        )
    )
    child_env.setdefault("CONCLAVE_STATE_DIR", str(STATE))
    cmd = [
        "uv",
        "run",
        "--group",
        "obs",
        "python",
        "-m",
        "observability",
        "serve",
        "--host",
        OBS_UI_HOST,
        "--port",
        str(OBS_UI_PORT),
    ]
    proc = subprocess.Popen(
        cmd, cwd=obs_cwd, env=child_env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True
    )
    OBS_UI_PID.write_text(str(proc.pid))
    deadline = time.time() + 20
    while not obs_ui_healthy():
        if not alive(proc.pid):
            sys.exit(f"obs-ui exited; see {LOGS / 'obs-ui.log'}")
        if time.time() > deadline:
            sys.exit(f"obs-ui did not become healthy at http://{OBS_UI_HOST}:{OBS_UI_PORT}/healthz")
        time.sleep(0.25)
    print(f"Agent Plinko Observatory is up: http://{OBS_UI_HOST}:{OBS_UI_PORT}")


def obs_ui_down() -> None:
    pid = _obs_ui_pid()
    if pid and alive(pid):
        try:
            os.killpg(pid, signal.SIGTERM)
        except OSError:
            pass
        print("  stopped obs-ui")
    OBS_UI_PID.unlink(missing_ok=True)


def obs_ui_status() -> None:
    state = "healthy" if obs_ui_healthy() else "stopped"
    print(f"  {'obs-ui':14} {state}  (http://{OBS_UI_HOST}:{OBS_UI_PORT})")
