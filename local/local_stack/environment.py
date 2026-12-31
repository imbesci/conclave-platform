from __future__ import annotations

import os
import subprocess
from pathlib import Path

from local_stack.health import grafana_healthy
from local_stack.node import node_bin
from local_stack.settings import BASE_ENV, OTLP_PORT, ROOT
from local_stack.shared_secrets import local_secret


def env(extra: dict[str, str] | None = None) -> dict[str, str]:
    e = {k: v for k, v in os.environ.items() if not k.startswith("VIRTUAL_ENV")}
    e.update(BASE_ENV)
    if node_bin():
        e["PATH"] = os.pathsep.join([str(Path(node_bin()).parent), e.get("PATH", "")])
    e["CONCLAVE_SERVICE_TOKEN"] = local_secret("CONCLAVE_SERVICE_TOKEN", "service-token")
    e["CRM_API_KEY"] = local_secret("CRM_API_KEY", "crm-key")
    if "OTEL_EXPORTER_OTLP_ENDPOINT" not in e and grafana_healthy():
        e["OTEL_EXPORTER_OTLP_ENDPOINT"] = f"http://127.0.0.1:{OTLP_PORT}"
    e.update(extra or {})
    return e


def run(repo: str, cmd: list[str], extra: dict[str, str] | None = None) -> None:
    print(f"  {repo}$ {' '.join(cmd)}")
    subprocess.run(cmd, cwd=ROOT / repo, env=env(extra), check=True)
