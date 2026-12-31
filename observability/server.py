"""Lightweight, hardened HTTP frontend service for Conclave Agent Plinko observability.

Runs on its own port (default ``127.0.0.1:8095``) using only the Python standard library + psycopg
(via ``observability.databases`` and ``observability.plinko``). Enforces Host-header allowlisting against
DNS rebinding and optional ``CONCLAVE_OBS_TOKEN`` authentication when exposed beyond loopback.
"""

from __future__ import annotations

import os

from observability.access_guard import GuardConfig
from observability.request_handler import ObsHTTPServer

DEFAULT_HOST = os.environ.get("CONCLAVE_OBS_UI_HOST", "127.0.0.1")


DEFAULT_PORT = int(os.environ.get("CONCLAVE_OBS_UI_PORT", "8095"))


def create_server(
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    *,
    allowed_hosts: set[str] | None = None,
    token: str | None = None,
) -> ObsHTTPServer:
    guard = GuardConfig(host, allowed_hosts=allowed_hosts, token=token)
    return ObsHTTPServer((host, port), guard)


def serve(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> None:
    httpd = create_server(host, port)
    actual_port = httpd.server_address[1]
    print(f"Conclave Agent Plinko Observatory listening on http://{host}:{actual_port}", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    serve()
