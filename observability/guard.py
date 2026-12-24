"""Who may open the Observatory. It shows every room, so by default only this machine, under its own names."""

from __future__ import annotations

import hmac
import os
from http.cookies import SimpleCookie
from urllib.parse import parse_qs

from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import HTMLResponse, PlainTextResponse, RedirectResponse
from starlette.types import ASGIApp, Receive, Scope, Send

LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})
COOKIE = "conclave_obs"
SIGN_IN = """<!doctype html><html lang="en"><meta charset="utf-8"><title>Conclave Observatory</title>
<form method="post" action="/sign-in" style="font:16px system-ui;margin:15vh auto;width:20rem">
<label>Access token<br><input type="password" name="token" autofocus required style="width:100%;margin:.5rem 0"></label>
<button>Open</button></form></html>"""


def _name(host: str) -> str:
    """The host without its port: `[::1]:8090` is `::1`."""
    return (host[1:].partition("]")[0] if host.startswith("[") else host.partition(":")[0]).lower()


class Guard:
    """Refuses unknown Host names (another site's page could otherwise point its own name here and read everything),
    and asks for `CONCLAVE_OBS_TOKEN` when one is set."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        if _name(headers.get("host", "")) not in _hosts:
            text = "This address is not allowed. Add it to CONCLAVE_OBS_ALLOWED_HOSTS."
            await PlainTextResponse(text, status_code=400)(scope, receive, send)
        elif scope["path"] == "/healthz" or not _token or _signed_in(headers):
            await self.app(scope, receive, send)
        elif scope["path"] == "/sign-in" and scope["method"] == "POST":
            form = parse_qs((await Request(scope, receive).body()).decode("utf-8", "replace"))
            response = HTMLResponse(SIGN_IN, status_code=401)
            if _matches(form.get("token", [""])[0]):
                response = RedirectResponse("/", status_code=303)
                response.set_cookie(COOKIE, _token, httponly=True, samesite="strict")
            await response(scope, receive, send)
        elif scope["path"] == "/":
            await HTMLResponse(SIGN_IN, status_code=401)(scope, receive, send)
        else:
            await PlainTextResponse("Sign in first.", status_code=401)(scope, receive, send)


def _matches(given: str) -> bool:
    return hmac.compare_digest(given.encode(), _token.encode())


def _signed_in(headers: Headers) -> bool:
    scheme, _, bearer = headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and _matches(bearer.strip()):
        return True
    cookie = SimpleCookie(headers.get("cookie", "")).get(COOKIE)
    return cookie is not None and _matches(cookie.value)


def configure(host: str) -> None:
    """Set the allowed names and the token; stop if others could reach the server without one."""
    global _hosts, _token
    extra = {_name(h.strip()) for h in os.environ.get("CONCLAVE_OBS_ALLOWED_HOSTS", "").split(",") if h.strip()}
    _token = os.environ.get("CONCLAVE_OBS_TOKEN", "")
    if ((extra | {host}) - LOOPBACK) and not _token:
        raise SystemExit("The Observatory shows every room. Set CONCLAVE_OBS_TOKEN to open it beyond this machine.")
    _hosts = LOOPBACK | extra | {host}


_hosts: frozenset[str] = LOOPBACK
_token = ""
configure(os.environ.get("CONCLAVE_OBS_HOST", "127.0.0.1"))
