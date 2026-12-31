from __future__ import annotations

import re

_TRACE_ID_RE = re.compile(r"^[0-9a-f]{32}$")


_TRACEPARENT_RE = re.compile(r"^[0-9a-f]{2}-([0-9a-f]{32})-[0-9a-f]{16}-[0-9a-f]{2}$")


_XRAY_TRACE_RE = re.compile(r"^1-([0-9a-f]{8})-([0-9a-f]{24})$")


def normalize_trace_id(raw: str) -> str:
    """Accept a 32-hex W3C trace_id, a full W3C traceparent, or an AWS X-Ray trace ID (1-8hex-24hex)."""
    cleaned = raw.strip().lower()
    if _TRACE_ID_RE.fullmatch(cleaned) and cleaned != "0" * 32:
        return cleaned
    m = _TRACEPARENT_RE.fullmatch(cleaned)
    if m and m.group(1) != "0" * 32:
        return m.group(1)
    xm = _XRAY_TRACE_RE.fullmatch(cleaned)
    if xm:
        tid = xm.group(1) + xm.group(2)
        if tid != "0" * 32:
            return tid
    raise ValueError(f"invalid trace_id / traceparent / X-Ray ID: {raw!r}")
