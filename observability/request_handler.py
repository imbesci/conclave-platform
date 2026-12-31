from __future__ import annotations

import json
import mimetypes
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from observability import audit_files, log_search, safe_paths, scrubbing
from observability.access_guard import COOKIE_NAME, GuardConfig
from observability.plinko import galton, harness_meta, lanes, lists, space_runs, task_board
from observability.sign_in_page import _SIGN_IN_HTML

WEB_DIR = Path(__file__).resolve().parent / "web"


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

    def _send_tasks(self, qs: dict[str, list[str]]) -> None:
        limit = int((qs.get("limit") or ["60"])[0])
        q = (qs.get("q") or [""])[0].strip()
        status = (qs.get("status") or [""])[0].strip()
        space = (qs.get("space") or [""])[0].strip()
        space_id = (qs.get("space_id") or [""])[0].strip()
        include_empty = (qs.get("all") or ["0"])[0] in ("1", "true") or bool(space_id)
        tasks = lists.list_tasks(
            limit=limit,
            query=q,
            status=status,
            space=space,
            space_id=space_id,
            only_with_harness=not include_empty,
        )
        self._send_json({"tasks": tasks, "lanes": lanes.LANES, "slots": lanes.SLOTS})

    def _send_comparison(self, qs: dict[str, list[str]]) -> None:
        a_id = (qs.get("a") or [""])[0].strip()
        b_id = (qs.get("b") or [""])[0].strip()
        if not a_id or not b_id:
            self._send_json({"error": "pass ?a=<task_id>&b=<task_id>"}, status=HTTPStatus.BAD_REQUEST)
            return
        self._send_json(
            {
                "a": task_board.build_plinko_task(a_id),
                "b": task_board.build_plinko_task(b_id),
                "lanes": lanes.LANES,
                "slots": lanes.SLOTS,
            }
        )

    def _send_galton(self, qs: dict[str, list[str]]) -> None:
        raw_ids = (qs.get("ids") or [""])[0].strip()
        ids = [x.strip() for x in raw_ids.split(",") if x.strip()] if raw_ids else None
        limit = int((qs.get("limit") or ["12"])[0])
        space = (qs.get("space") or [""])[0].strip()
        space_id = (qs.get("space_id") or [""])[0].strip()
        agg = galton.build_galton_aggregate(ids, limit=limit, space=space, space_id=space_id)
        self._send_json({"galton": agg, "lanes": lanes.LANES, "slots": lanes.SLOTS})

    def _answer_api(self, path: str, qs: dict[str, list[str]]) -> bool:
        """Answers an API path. False when there is no such path."""
        if path == "/api/meta":
            self._send_json(
                {
                    "lanes": lanes.LANES,
                    "slots": lanes.SLOTS,
                    "service": "conclave-obs-ui",
                    "port": self.server.server_address[1],
                }
            )
            return True

        if path == "/api/spaces":
            limit = int((qs.get("limit") or ["50"])[0])
            q = (qs.get("q") or [""])[0].strip()
            spaces = lists.list_spaces(query=q, limit=limit)
            self._send_json({"spaces": spaces})
            return True

        if path.startswith("/api/spaces/"):
            sid = unquote(path[len("/api/spaces/") :]).strip("/")
            if sid:
                limit = int((qs.get("limit") or ["200"])[0])
                q = (qs.get("q") or [""])[0].strip()
                status = (qs.get("status") or [""])[0].strip()
                result = space_runs.get_space_runs(sid, status=status, query=q, limit=limit)
                self._send_json({**result, "lanes": lanes.LANES, "slots": lanes.SLOTS})
                return True

        if path == "/api/tasks":
            self._send_tasks(qs)
            return True

        if path.startswith("/api/tasks/") and path.endswith("/plinko"):
            tid = unquote(path[len("/api/tasks/") : -len("/plinko")]).strip("/")
            data = task_board.build_plinko_task(tid)
            self._send_json({"task": data, "lanes": lanes.LANES, "slots": lanes.SLOTS})
            return True

        if path.startswith("/api/tasks/") and path.endswith("/logs"):
            tid = unquote(path[len("/api/tasks/") : -len("/logs")]).strip("/")
            harness_meta._validate_task_id(tid)
            limit = int((qs.get("limit") or ["200"])[0])
            logs = log_search.query_logs(task_id=tid, limit=limit)
            self._send_json({"taskId": tid, "logs": logs})
            return True

        if path == "/api/compare":
            self._send_comparison(qs)
            return True

        if path == "/api/galton":
            self._send_galton(qs)
            return True

        if path == "/api/audit/verify":
            self._send_json(audit_files.verify_worm_chain())
            return True
        return False

    def _send_index(self) -> None:
        index = WEB_DIR / "index.html"
        if not index.is_file():
            self._send_text("Frontend assets missing", status=HTTPStatus.INTERNAL_SERVER_ERROR)
            return
        self._send_bytes(index.read_bytes(), content_type="text/html; charset=utf-8")

    def _send_asset(self, path: str) -> None:
        rel = unquote(path[len("/assets/") :])
        try:
            target = safe_paths.safe_resolve_under(WEB_DIR, rel)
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
            self._send_index()
            return

        if path.startswith("/assets/"):
            self._send_asset(path)
            return

        try:
            if self._answer_api(path, qs):
                return
        except ValueError as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        except FileNotFoundError as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.NOT_FOUND)
            return
        except Exception as exc:
            self._send_json(
                {"error": scrubbing.scrub_text(f"{type(exc).__name__}: {exc}")},
                status=HTTPStatus.INTERNAL_SERVER_ERROR,
            )
            return

        self._send_json({"error": "not found"}, status=HTTPStatus.NOT_FOUND)
