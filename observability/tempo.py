from __future__ import annotations

import base64
import datetime
import http.client
import json
import re
import urllib.request
from typing import Any

from observability.scrubbing import scrub_obj, scrub_text
from observability.settings import OBS_PORT

_MAX_TEMPO_BYTES = 5 * 1024 * 1024


def _decode_otlp_id(val: Any) -> str:
    if not val:
        return ""
    s = str(val).strip()
    if re.fullmatch(r"[0-9a-fA-F]{16}|[0-9a-fA-F]{32}", s):
        return s.lower()
    try:
        return base64.b64decode(s).hex()
    except Exception:
        return s


def _otlp_attrs(items: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if not isinstance(items, list):
        return out
    for it in items:
        if not isinstance(it, dict) or "key" not in it:
            continue
        k = str(it["key"])
        v = it.get("value")
        if isinstance(v, dict):
            for vt in ("stringValue", "intValue", "doubleValue", "boolValue"):
                if vt in v:
                    out[k] = v[vt]
                    break
            else:
                out[k] = v
        else:
            out[k] = v
    return scrub_obj(out)


def _read_bounded_json(resp: Any, limit: int = _MAX_TEMPO_BYTES) -> Any:
    raw = resp.read(limit + 1)
    if len(raw) > limit:
        raise ValueError(f"Tempo response exceeded {limit} byte cap")
    return json.loads(raw.decode("utf-8", errors="replace"))


def fetch_tempo_trace(trace_id: str) -> tuple[bool, list[dict[str, Any]]]:
    """Query local Grafana Tempo for OTLP spans matching ``trace_id``. Returns ``(available, spans)``."""
    base = f"http://127.0.0.1:{OBS_PORT}"
    try:
        with urllib.request.urlopen(f"{base}/api/datasources", timeout=2) as r:
            ds_list = _read_bounded_json(r, limit=1 * 1024 * 1024)
    except (OSError, http.client.HTTPException, ValueError):
        return False, []
    tempo_uid = next(
        (
            str(d.get("uid"))
            for d in (ds_list if isinstance(ds_list, list) else [])
            if isinstance(d, dict) and d.get("type") == "tempo"
        ),
        None,
    )
    if not tempo_uid:
        return False, []
    try:
        url = f"{base}/api/datasources/proxy/uid/{tempo_uid}/api/traces/{trace_id}"
        with urllib.request.urlopen(url, timeout=3) as r:
            raw = _read_bounded_json(r, limit=_MAX_TEMPO_BYTES)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return True, []
        return False, []
    except (OSError, http.client.HTTPException, ValueError):
        return False, []

    spans: list[dict[str, Any]] = []
    for batch in raw.get("batches") or []:
        res_attrs = _otlp_attrs((batch.get("resource") or {}).get("attributes"))
        svc = str(res_attrs.get("service.name") or "unknown")
        for ss in batch.get("scopeSpans") or batch.get("instrumentationLibrarySpans") or []:
            for sp in ss.get("spans") or []:
                st_ns = int(sp.get("startTimeUnixNano") or 0)
                en_ns = int(sp.get("endTimeUnixNano") or st_ns)
                st_iso = (
                    datetime.datetime.fromtimestamp(st_ns / 1e9, tz=datetime.UTC).strftime(
                        "%Y-%m-%dT%H:%M:%S.%f"
                    )[:-3]
                    + "Z"
                    if st_ns
                    else ""
                )
                status = sp.get("status") or {}
                spans.append(
                    {
                        "trace_id": _decode_otlp_id(sp.get("traceId")) or trace_id,
                        "span_id": _decode_otlp_id(sp.get("spanId")),
                        "parent_span_id": _decode_otlp_id(sp.get("parentSpanId")),
                        "service": svc,
                        "name": str(sp.get("name") or ""),
                        "start_ts": st_iso,
                        "duration_ms": round(max(0, en_ns - st_ns) / 1e6, 2),
                        "status": str(status.get("code") or "UNSET"),
                        "error_message": scrub_text(str(status.get("message") or "")) or None,
                        "attributes": _otlp_attrs(sp.get("attributes")),
                    }
                )
    spans.sort(key=lambda s: s["start_ts"])
    return True, spans
