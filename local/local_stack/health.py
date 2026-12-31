from __future__ import annotations

import http.client
import json
import socket
import urllib.request

from local_stack.settings import OBS_PORT


def healthy(check: str) -> bool:
    if not check:
        return True
    try:
        if check.startswith("tcp:"):
            with socket.create_connection(("localhost", int(check[4:])), timeout=1):
                return True
        with urllib.request.urlopen(check, timeout=2) as r:
            return r.status == 200
    except (OSError, http.client.HTTPException):
        return False


def grafana_healthy() -> bool:
    """Confirm 127.0.0.1:OBS_PORT is specifically Grafana (not an unrelated local dev server on port 3000)."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{OBS_PORT}/api/health", timeout=2) as r:
            if r.status != 200:
                return False
            data = json.loads(r.read(4096).decode("utf-8", errors="replace"))
            return isinstance(data, dict) and data.get("database") == "ok" and "version" in data
    except (OSError, http.client.HTTPException, ValueError):
        return False
