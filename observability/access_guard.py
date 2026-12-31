from __future__ import annotations

import hmac
import os
from http.cookies import SimpleCookie
from typing import Any

LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})


COOKIE_NAME = "conclave_obs_ui"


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
