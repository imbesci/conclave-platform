from __future__ import annotations

import re
from typing import Any

from observability import scrubbing

_WS_RE = re.compile(r"\s+")


def _clean_trunc(text: str, limit: int) -> str:
    cleaned = re.sub(r"</?harness>", "", text or "")
    s = _WS_RE.sub(" ", cleaned.replace("**", "")).strip()
    if len(s) <= limit:
        return s
    cut = s[:limit].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return (cut if len(cut) > limit * 0.55 else s[:limit]) + "…"


def _short_args(args: Any) -> str:
    if not isinstance(args, dict):
        return _clean_trunc(scrubbing.scrub_text(str(args or "")), 140)
    parts: list[str] = []
    for k, v in list(args.items())[:4]:
        if scrubbing.SENSITIVE_KEY_RE.search(str(k)):
            parts.append(f"{k}=[REDACTED]")
        elif isinstance(v, str):
            val = _clean_trunc(scrubbing.scrub_text(v), 56)
            parts.append(f"{k}={val!r}")
        elif isinstance(v, (int, float, bool)):
            parts.append(f"{k}={v}")
        elif isinstance(v, list):
            parts.append(f"{k}=[{len(v)} items]")
        elif isinstance(v, dict):
            parts.append(f"{k}={{…}}")
    return _clean_trunc(", ".join(parts), 160)


def _extract_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            str(item.get("text") or "")
            for item in content
            if isinstance(item, dict) and item.get("type") == "text"
        )
    return ""


def _extract_thinking(content: Any) -> str:
    if not isinstance(content, list):
        return ""
    for item in content:
        if isinstance(item, dict) and item.get("type") == "thinking":
            raw = str(item.get("thinking") or item.get("text") or "").strip()
            if raw:
                return _clean_trunc(scrubbing.scrub_text(raw.replace("`", "")), 220)
    return ""
