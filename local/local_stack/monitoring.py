from __future__ import annotations

import shutil
import subprocess
import sys
import time

from local_stack.health import grafana_healthy
from local_stack.settings import OBS_COMPOSE, OBS_PORT, OTLP_PORT, PLATFORM


def obs_up() -> None:
    if not shutil.which("docker"):
        sys.exit(
            "docker is needed for grafana/otel-lgtm (`make obs-up`). Use `uv run --group obs python -m observability` for CLI diagnostics."
        )
    subprocess.run(["docker", "compose", "-f", str(OBS_COMPOSE), "up", "-d"], cwd=PLATFORM, check=True)
    deadline = time.time() + 60
    while not grafana_healthy():
        if time.time() > deadline:
            sys.exit(f"otel-lgtm did not become healthy at http://127.0.0.1:{OBS_PORT}/api/health")
        time.sleep(0.5)
    print(f"Grafana OTel-LGTM is up: http://127.0.0.1:{OBS_PORT}  (OTLP HTTP: http://127.0.0.1:{OTLP_PORT})")


def obs_down() -> None:
    if shutil.which("docker"):
        subprocess.run(["docker", "compose", "-f", str(OBS_COMPOSE), "down"], cwd=PLATFORM, check=False)


def obs_status() -> None:
    state = "healthy" if grafana_healthy() else "stopped"
    print(f"  {'observability':14} {state}  (http://127.0.0.1:{OBS_PORT})")
