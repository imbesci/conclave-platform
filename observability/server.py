"""Lightweight, hardened HTTP frontend service for Conclave Agent Plinko observability.

Runs on its own port (default ``127.0.0.1:8095``) using only the Python standard library + psycopg
(via ``observability.cli`` and ``observability.plinko``). Enforces Host-header allowlisting against
DNS rebinding and optional ``CONCLAVE_OBS_TOKEN`` authentication when exposed beyond loopback.
"""

from __future__ import annotations

import hmac
import json
import mimetypes
import os
import sys
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from observability import cli, plinko

WEB_DIR = Path(__file__).resolve().parent / "web"
LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})
COOKIE_NAME = "conclave_obs_ui"
DEFAULT_HOST = os.environ.get("CONCLAVE_OBS_UI_HOST", "127.0.0.1")
DEFAULT_PORT = int(os.environ.get("CONCLAVE_OBS_UI_PORT", "8095"))

_SIGN_IN_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Conclave · Agent Plinko Observatory</title>
<style>
  *{box-sizing:border-box}
  body{font:15px -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;background:#080a0f;color:#f1f4fa;
       display:flex;align-items:center;justify-content:center;min-height:100dvh;margin:0;padding:18px}
  form{background:#111520;border:1px solid rgba(255,255,255,.1);border-radius:14px;padding:24px;width:100%;max-width:340px;
       box-shadow:0 16px 40px rgba(0,0,0,.45)}
  h1{font-size:17px;margin:0 0 6px;letter-spacing:-.02em}
  p{font-size:13px;color:#8f9bb3;margin:0 0 18px;line-height:1.45}
  input{width:100%;padding:11px 12px;border-radius:9px;border:1px solid rgba(255,255,255,.15);
        background:#080a0f;color:#f1f4fa;margin-bottom:12px;font-size:16px;-webkit-appearance:none}
  input:focus{outline:none;border-color:#6e95ff;box-shadow:0 0 0 3px rgba(79,124,255,.22)}
  button{width:100%;padding:11px 14px;border-radius:9px;border:0;background:#4f7cff;color:#fff;
         font-weight:600;cursor:pointer;font-size:15px}
</style></head>
<body><form method="post" action="/sign-in">
  <h1>Conclave · Agent Plinko</h1>
  <p>Enter <code>CONCLAVE_OBS_TOKEN</code> to view live trajectories.</p>
  <input type="password" name="token" placeholder="Access token" autocomplete="current-password" autofocus required>
  <button type="submit">Open Observatory</button>
</form></body></html>"""


def _host_name(host_header: str) -> str:
    h = (host_header or "").strip()
    if h.startswith("["):
        return h[1:].partition("]")[0].lower()
    return h.partition(":")[0].lower()


class GuardConfig:
    """Host-header + optional token guard for the local observability UI server."""

    def __init__(
        self, bind_host: str, *, allowed_hosts: set[str] | None = None, token: str | None = None
    ) -> None:
        extra = allowed_hosts
        if extra is None:
            raw = os.environ.get("CONCLAVE_OBS_ALLOWED_HOSTS", "")
            extra = {_host_name(h) for h in raw.split(",") if h.strip()}
        tok = os.environ.get("CONCLAVE_OBS_TOKEN", "") if token is None else token
        bind_norm = _host_name(bind_host)
        if ((extra | {bind_norm}) - LOOPBACK) and not tok:
            raise SystemExit(
                "Observability UI shows every room. Set CONCLAVE_OBS_TOKEN to open it beyond loopback."
            )
        self.hosts: frozenset[str] = frozenset(LOOPBACK | extra | {bind_norm})
        self.token: str = tok

    def host_allowed(self, host_header: str) -> bool:
        return _host_name(host_header) in self.hosts

    def token_matches(self, candidate: str) -> bool:
        return bool(self.token) and hmac.compare_digest(candidate.encode("utf-8"), self.token.encode("utf-8"))

    def is_authorized(self, headers: Any) -> bool:
        if not self.token:
            return True
        auth = str(headers.get("Authorization") or "")
        scheme, _, bearer = auth.partition(" ")
        if scheme.lower() == "bearer" and self.token_matches(bearer.strip()):
            return True
        cookie_hdr = str(headers.get("Cookie") or "")
        if cookie_hdr:
            c = SimpleCookie()
            try:
                c.load(cookie_hdr)
            except Exception:
                return False
            morsel = c.get(COOKIE_NAME)
            if morsel is not None and self.token_matches(morsel.value):
                return True
        return False


class ObsHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, server_address: tuple[str, int], guard: GuardConfig) -> None:
        self.guard = guard
        super().__init__(server_address, ObsRequestHandler)


class ObsRequestHandler(BaseHTTPRequestHandler):
    server: ObsHTTPServer

    def log_message(self, fmt: str, *args: Any) -> None:
        sys.stderr.write(f"[obs-ui] {self.address_string()} - {fmt % args}\n")
        sys.stderr.flush()

    def _send_security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'",
        )

    def _send_bytes(
        self,
        body: bytes,
        *,
        status: int = HTTPStatus.OK,
        content_type: str = "application/octet-stream",
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self._send_security_headers()
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, payload: Any, *, status: int = HTTPStatus.OK) -> None:
        raw = json.dumps(payload, allow_nan=False).encode("utf-8")
        self._send_bytes(raw, status=status, content_type="application/json; charset=utf-8")

    def _send_text(self, text: str, *, status: int = HTTPStatus.OK) -> None:
        self._send_bytes(text.encode("utf-8"), status=status, content_type="text/plain; charset=utf-8")

    def _check_guard(self, path: str, *, allow_signin_post: bool = False) -> bool:
        guard = self.server.guard
        if not guard.host_allowed(str(self.headers.get("Host") or "")):
            self._send_text(
                "This address is not allowed. Add it to CONCLAVE_OBS_ALLOWED_HOSTS.",
                status=HTTPStatus.BAD_REQUEST,
            )
            return False
        if path == "/healthz" or (allow_signin_post and path == "/sign-in"):
            return True
        if not guard.is_authorized(self.headers):
            if path == "/" and self.command == "GET":
                self._send_bytes(
                    _SIGN_IN_HTML.encode("utf-8"),
                    status=HTTPStatus.UNAUTHORIZED,
                    content_type="text/html; charset=utf-8",
                )
            else:
                self._send_text("Sign in first.", status=HTTPStatus.UNAUTHORIZED)
            return False
        return True

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if not self._check_guard(parsed.path, allow_signin_post=True):
            return
        if parsed.path == "/sign-in":
            length = min(int(self.headers.get("Content-Length") or "0"), 4096)
            body = self.rfile.read(length).decode("utf-8", errors="replace")
            form = parse_qs(body)
            token = (form.get("token") or [""])[0]
            if self.server.guard.token_matches(token):
                cookie = f"{COOKIE_NAME}={self.server.guard.token}; Path=/; HttpOnly; SameSite=Strict"
                self._send_bytes(
                    b"",
                    status=HTTPStatus.SEE_OTHER,
                    content_type="text/plain; charset=utf-8",
                    extra_headers={"Location": "/", "Set-Cookie": cookie},
                )
            else:
                self._send_bytes(
                    _SIGN_IN_HTML.encode("utf-8"),
                    status=HTTPStatus.UNAUTHORIZED,
                    content_type="text/html; charset=utf-8",
                )
            return
        self._send_text("Method not allowed", status=HTTPStatus.METHOD_NOT_ALLOWED)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if not self._check_guard(path):
            return

        if path == "/healthz":
            self._send_json(
                {
                    "ok": True,
                    "service": "conclave-obs-ui",
                    "port": self.server.server_address[1],
                }
            )
            return

        if path == "/":
            index = WEB_DIR / "index.html"
            if not index.is_file():
                self._send_text("Frontend assets missing", status=HTTPStatus.INTERNAL_SERVER_ERROR)
                return
            self._send_bytes(index.read_bytes(), content_type="text/html; charset=utf-8")
            return

        if path.startswith("/assets/"):
            rel = unquote(path[len("/assets/") :])
            try:
                target = cli.safe_resolve_under(WEB_DIR, rel)
            except ValueError:
                self._send_text("Invalid asset path", status=HTTPStatus.BAD_REQUEST)
                return
            if not target.is_file() or target.is_symlink():
                self._send_text("Not found", status=HTTPStatus.NOT_FOUND)
                return
            ctype, _ = mimetypes.guess_type(str(target))
            self._send_bytes(
                target.read_bytes(), content_type=(ctype or "application/octet-stream") + "; charset=utf-8"
            )
            return

        try:
            if path == "/api/meta":
                self._send_json(
                    {
                        "lanes": plinko.LANES,
                        "slots": plinko.SLOTS,
                        "service": "conclave-obs-ui",
                        "port": self.server.server_address[1],
                    }
                )
                return

            if path == "/api/spaces":
                limit = int((qs.get("limit") or ["50"])[0])
                q = (qs.get("q") or [""])[0].strip()
                spaces = plinko.list_spaces(query=q, limit=limit)
                self._send_json({"spaces": spaces})
                return

            if path.startswith("/api/spaces/"):
                sid = unquote(path[len("/api/spaces/") :]).strip("/")
                if sid:
                    limit = int((qs.get("limit") or ["200"])[0])
                    q = (qs.get("q") or [""])[0].strip()
                    status = (qs.get("status") or [""])[0].strip()
                    result = plinko.get_space_runs(sid, status=status, query=q, limit=limit)
                    self._send_json({**result, "lanes": plinko.LANES, "slots": plinko.SLOTS})
                    return

            if path == "/api/tasks":
                limit = int((qs.get("limit") or ["60"])[0])
                q = (qs.get("q") or [""])[0].strip()
                status = (qs.get("status") or [""])[0].strip()
                space = (qs.get("space") or [""])[0].strip()
                space_id = (qs.get("space_id") or [""])[0].strip()
                include_empty = (qs.get("all") or ["0"])[0] in ("1", "true") or bool(space_id)
                tasks = plinko.list_tasks(
                    limit=limit,
                    query=q,
                    status=status,
                    space=space,
                    space_id=space_id,
                    only_with_harness=not include_empty,
                )
                self._send_json({"tasks": tasks, "lanes": plinko.LANES, "slots": plinko.SLOTS})
                return

            if path.startswith("/api/tasks/") and path.endswith("/plinko"):
                tid = unquote(path[len("/api/tasks/") : -len("/plinko")]).strip("/")
                data = plinko.build_plinko_task(tid)
                self._send_json({"task": data, "lanes": plinko.LANES, "slots": plinko.SLOTS})
                return

            if path.startswith("/api/tasks/") and path.endswith("/logs"):
                tid = unquote(path[len("/api/tasks/") : -len("/logs")]).strip("/")
                plinko._validate_task_id(tid)
                limit = int((qs.get("limit") or ["200"])[0])
                logs = cli.query_logs(task_id=tid, limit=limit)
                self._send_json({"taskId": tid, "logs": logs})
                return

            if path == "/api/compare":
                a_id = (qs.get("a") or [""])[0].strip()
                b_id = (qs.get("b") or [""])[0].strip()
                if not a_id or not b_id:
                    self._send_json({"error": "pass ?a=<task_id>&b=<task_id>"}, status=HTTPStatus.BAD_REQUEST)
                    return
                self._send_json(
                    {
                        "a": plinko.build_plinko_task(a_id),
                        "b": plinko.build_plinko_task(b_id),
                        "lanes": plinko.LANES,
                        "slots": plinko.SLOTS,
                    }
                )
                return

            if path == "/api/galton":
                raw_ids = (qs.get("ids") or [""])[0].strip()
                ids = [x.strip() for x in raw_ids.split(",") if x.strip()] if raw_ids else None
                limit = int((qs.get("limit") or ["12"])[0])
                space = (qs.get("space") or [""])[0].strip()
                space_id = (qs.get("space_id") or [""])[0].strip()
                agg = plinko.build_galton_aggregate(ids, limit=limit, space=space, space_id=space_id)
                self._send_json({"galton": agg, "lanes": plinko.LANES, "slots": plinko.SLOTS})
                return

            if path == "/api/audit/verify":
                self._send_json(cli.verify_worm_chain())
                return

        except ValueError as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        except FileNotFoundError as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.NOT_FOUND)
            return
        except Exception as exc:
            self._send_json(
                {"error": cli.scrub_text(f"{type(exc).__name__}: {exc}")},
                status=HTTPStatus.INTERNAL_SERVER_ERROR,
            )
            return

        self._send_json({"error": "not found"}, status=HTTPStatus.NOT_FOUND)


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
