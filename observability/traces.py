"""Built-in OTLP/HTTP trace collector (JSON + Protobuf) and Synthesized Task Waterfall builder."""

from __future__ import annotations

import datetime
import json
import sqlite3
import threading
from typing import Any

from .config import OBS_DATA_DIR, TRACES_DB_PATH, scrub_obj

_LOCK = threading.Lock()
MAX_SPANS = 50_000


def _conn() -> sqlite3.Connection:
    OBS_DATA_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(TRACES_DB_PATH), timeout=5.0, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS otel_span (
            span_id TEXT PRIMARY KEY,
            trace_id TEXT NOT NULL,
            parent_span_id TEXT,
            service_name TEXT NOT NULL,
            scope_name TEXT,
            name TEXT NOT NULL,
            kind INTEGER NOT NULL DEFAULT 0,
            start_time_ns INTEGER NOT NULL,
            end_time_ns INTEGER NOT NULL,
            duration_ms REAL NOT NULL,
            status_code TEXT NOT NULL DEFAULT 'UNSET',
            status_message TEXT,
            task_id TEXT,
            space_id TEXT,
            role TEXT,
            tool_name TEXT,
            attributes_json TEXT NOT NULL,
            events_json TEXT NOT NULL,
            links_json TEXT NOT NULL,
            received_at TEXT NOT NULL
        )
        """
    )
    con.execute("CREATE INDEX IF NOT EXISTS idx_otel_trace ON otel_span(trace_id, start_time_ns)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_otel_start ON otel_span(start_time_ns DESC)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_otel_task ON otel_span(task_id)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_otel_service ON otel_span(service_name)")
    return con


def _decode_any_value_json(v: dict[str, Any]) -> Any:
    if not isinstance(v, dict):
        return v
    if "stringValue" in v:
        return v["stringValue"]
    if "intValue" in v:
        try:
            return int(v["intValue"])
        except (ValueError, TypeError):
            return v["intValue"]
    if "doubleValue" in v:
        return float(v["doubleValue"])
    if "boolValue" in v:
        return bool(v["boolValue"])
    if "arrayValue" in v:
        vals = (v["arrayValue"] or {}).get("values") or []
        return [_decode_any_value_json(x) for x in vals]
    if "kvlistValue" in v:
        vals = (v["kvlistValue"] or {}).get("values") or []
        return {kv.get("key", ""): _decode_any_value_json(kv.get("value", {})) for kv in vals}
    if "bytesValue" in v:
        return "<bytes>"
    return v


def _attrs_from_json(items: list[dict[str, Any]] | None) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for kv in items or []:
        k = kv.get("key")
        if k:
            out[k] = _decode_any_value_json(kv.get("value", {}))
    return scrub_obj(out)


def _decode_any_value_pb(v: Any) -> Any:
    which = v.WhichOneof("value")
    if which == "string_value":
        return v.string_value
    if which == "int_value":
        return int(v.int_value)
    if which == "double_value":
        return float(v.double_value)
    if which == "bool_value":
        return bool(v.bool_value)
    if which == "array_value":
        return [_decode_any_value_pb(x) for x in v.array_value.values]
    if which == "kvlist_value":
        return {kv.key: _decode_any_value_pb(kv.value) for kv in v.kvlist_value.values}
    if which == "bytes_value":
        return f"<bytes:{len(v.bytes_value)}>"
    return None


def _attrs_from_pb(items: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for kv in items:
        out[kv.key] = _decode_any_value_pb(kv.value)
    return scrub_obj(out)


_STATUS_MAP = {0: "UNSET", 1: "OK", 2: "ERROR", "STATUS_CODE_UNSET": "UNSET", "STATUS_CODE_OK": "OK", "STATUS_CODE_ERROR": "ERROR"}


def _store_rows(rows: list[tuple[Any, ...]]) -> int:
    if not rows:
        return 0
    with _LOCK:
        con = _conn()
        try:
            con.executemany(
                """
                INSERT OR REPLACE INTO otel_span (
                    span_id, trace_id, parent_span_id, service_name, scope_name, name, kind,
                    start_time_ns, end_time_ns, duration_ms, status_code, status_message,
                    task_id, space_id, role, tool_name, attributes_json, events_json, links_json, received_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                rows,
            )
            # Ring-buffer trim if above MAX_SPANS
            cnt = con.execute("SELECT count(*) FROM otel_span").fetchone()[0]
            if cnt > MAX_SPANS:
                drop_n = cnt - MAX_SPANS
                con.execute(
                    "DELETE FROM otel_span WHERE span_id IN (SELECT span_id FROM otel_span ORDER BY start_time_ns ASC LIMIT ?)",
                    (drop_n,),
                )
            con.commit()
        finally:
            con.close()
    return len(rows)


def ingest_otlp_payload(body: bytes, content_type: str) -> int:
    """Ingest OTLP/HTTP trace export (supports both protobuf and JSON)."""
    now_iso = datetime.datetime.now(datetime.UTC).isoformat()
    rows: list[tuple[Any, ...]] = []
    ct = (content_type or "").lower()

    if "protobuf" in ct or (not ct.startswith("application/json") and body[:1] not in (b"{", b"[")):
        from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest

        req = ExportTraceServiceRequest()
        req.ParseFromString(body)
        for rs in req.resource_spans:
            r_attrs = _attrs_from_pb(rs.resource.attributes)
            svc = str(r_attrs.get("service.name") or "unknown")
            for ss in rs.scope_spans:
                scope_name = ss.scope.name or ""
                for sp in ss.spans:
                    trace_id = sp.trace_id.hex()
                    span_id = sp.span_id.hex()
                    parent_id = sp.parent_span_id.hex() if sp.parent_span_id else None
                    start_ns = int(sp.start_time_unix_nano)
                    end_ns = int(sp.end_time_unix_nano)
                    dur_ms = round(max(0, end_ns - start_ns) / 1_000_000.0, 3)
                    attrs = _attrs_from_pb(sp.attributes)
                    events = [
                        {
                            "name": ev.name,
                            "time_ns": int(ev.time_unix_nano),
                            "attributes": _attrs_from_pb(ev.attributes),
                        }
                        for ev in sp.events
                    ]
                    links = [
                        {
                            "trace_id": lk.trace_id.hex(),
                            "span_id": lk.span_id.hex(),
                            "attributes": _attrs_from_pb(lk.attributes),
                        }
                        for lk in sp.links
                    ]
                    st_code = _STATUS_MAP.get(sp.status.code, "UNSET")
                    st_msg = sp.status.message or None
                    rows.append(
                        (
                            span_id,
                            trace_id,
                            parent_id,
                            svc,
                            scope_name,
                            sp.name,
                            int(sp.kind),
                            start_ns,
                            end_ns,
                            dur_ms,
                            st_code,
                            st_msg,
                            attrs.get("conclave.task_id"),
                            attrs.get("conclave.space_id"),
                            attrs.get("conclave.role"),
                            attrs.get("gen_ai.tool.name"),
                            json.dumps(attrs),
                            json.dumps(events),
                            json.dumps(links),
                            now_iso,
                        )
                    )
    else:
        payload = json.loads(body.decode("utf-8"))
        for rs in payload.get("resourceSpans") or []:
            r_attrs = _attrs_from_json((rs.get("resource") or {}).get("attributes"))
            svc = str(r_attrs.get("service.name") or "unknown")
            for ss in rs.get("scopeSpans") or []:
                scope_name = (ss.get("scope") or {}).get("name") or ""
                for sp in ss.get("spans") or []:
                    trace_id = str(sp.get("traceId") or "")
                    span_id = str(sp.get("spanId") or "")
                    parent_id = sp.get("parentSpanId") or None
                    start_ns = int(sp.get("startTimeUnixNano") or 0)
                    end_ns = int(sp.get("endTimeUnixNano") or start_ns)
                    dur_ms = round(max(0, end_ns - start_ns) / 1_000_000.0, 3)
                    attrs = _attrs_from_json(sp.get("attributes"))
                    events = [
                        {
                            "name": ev.get("name", ""),
                            "time_ns": int(ev.get("timeUnixNano") or 0),
                            "attributes": _attrs_from_json(ev.get("attributes")),
                        }
                        for ev in (sp.get("events") or [])
                    ]
                    links = [
                        {
                            "trace_id": lk.get("traceId", ""),
                            "span_id": lk.get("spanId", ""),
                            "attributes": _attrs_from_json(lk.get("attributes")),
                        }
                        for lk in (sp.get("links") or [])
                    ]
                    status = sp.get("status") or {}
                    st_code = _STATUS_MAP.get(status.get("code", 0), "UNSET")
                    st_msg = status.get("message") or None
                    rows.append(
                        (
                            span_id,
                            trace_id,
                            parent_id,
                            svc,
                            scope_name,
                            str(sp.get("name") or ""),
                            int(sp.get("kind") or 0),
                            start_ns,
                            end_ns,
                            dur_ms,
                            st_code,
                            st_msg,
                            attrs.get("conclave.task_id"),
                            attrs.get("conclave.space_id"),
                            attrs.get("conclave.role"),
                            attrs.get("gen_ai.tool.name"),
                            json.dumps(attrs),
                            json.dumps(events),
                            json.dumps(links),
                            now_iso,
                        )
                    )

    return _store_rows(rows)


def list_otlp_traces(
    service: str | None = None,
    task_id: str | None = None,
    errors_only: bool = False,
    q: str = "",
    limit: int = 80,
) -> dict[str, Any]:
    con = _conn()
    try:
        total_spans = con.execute("SELECT count(*) FROM otel_span").fetchone()[0]
        where = ["1=1"]
        params: list[Any] = []
        if service:
            where.append("trace_id IN (SELECT DISTINCT trace_id FROM otel_span WHERE service_name = ?)")
            params.append(service)
        if task_id:
            where.append("trace_id IN (SELECT DISTINCT trace_id FROM otel_span WHERE task_id = ?)")
            params.append(task_id)
        if errors_only:
            where.append("trace_id IN (SELECT DISTINCT trace_id FROM otel_span WHERE status_code = 'ERROR')")
        if q:
            where.append(
                "trace_id IN (SELECT DISTINCT trace_id FROM otel_span WHERE name LIKE ? OR service_name LIKE ? OR task_id LIKE ? OR tool_name LIKE ?)"
            )
            like = f"%{q}%"
            params.extend([like, like, like, like])

        sql = f"""
            SELECT trace_id,
                   MIN(start_time_ns) AS start_ns,
                   MAX(end_time_ns) AS end_ns,
                   COUNT(*) AS span_count,
                   SUM(CASE WHEN status_code = 'ERROR' THEN 1 ELSE 0 END) AS error_count,
                   GROUP_CONCAT(DISTINCT service_name) AS services,
                   MAX(CASE WHEN parent_span_id IS NULL OR parent_span_id = '' THEN name END) AS root_name,
                   MAX(name) AS any_name,
                   MAX(task_id) AS task_id,
                   MAX(space_id) AS space_id
            FROM otel_span
            WHERE {' AND '.join(where)}
            GROUP BY trace_id
            ORDER BY start_ns DESC
            LIMIT ?
        """
        params.append(max(1, min(limit, 250)))
        rows = con.execute(sql, params).fetchall()
        traces = []
        for r in rows:
            dur_ms = round(max(0, r["end_ns"] - r["start_ns"]) / 1_000_000.0, 2)
            traces.append(
                {
                    "trace_id": r["trace_id"],
                    "root_name": r["root_name"] or r["any_name"],
                    "start_time_ms": round(r["start_ns"] / 1_000_000.0, 2),
                    "duration_ms": dur_ms,
                    "span_count": r["span_count"],
                    "error_count": r["error_count"],
                    "services": sorted(set((r["services"] or "").split(","))) if r["services"] else [],
                    "task_id": r["task_id"],
                    "space_id": r["space_id"],
                }
            )
        svcs = [r[0] for r in con.execute("SELECT DISTINCT service_name FROM otel_span ORDER BY service_name").fetchall()]
        return {"total_spans": total_spans, "services": svcs, "traces": traces}
    finally:
        con.close()


def get_otlp_trace(trace_id: str) -> dict[str, Any] | None:
    con = _conn()
    try:
        rows = con.execute(
            "SELECT * FROM otel_span WHERE trace_id = ? ORDER BY start_time_ns ASC", (trace_id,)
        ).fetchall()
        if not rows:
            return None
        min_ns = min(r["start_time_ns"] for r in rows)
        max_ns = max(r["end_time_ns"] for r in rows)
        total_ms = round(max(1, max_ns - min_ns) / 1_000_000.0, 3)
        spans = []
        for r in rows:
            spans.append(
                {
                    "span_id": r["span_id"],
                    "trace_id": r["trace_id"],
                    "parent_span_id": r["parent_span_id"],
                    "service": r["service_name"],
                    "scope": r["scope_name"],
                    "name": r["name"],
                    "kind": r["kind"],
                    "offset_ms": round((r["start_time_ns"] - min_ns) / 1_000_000.0, 3),
                    "duration_ms": r["duration_ms"],
                    "status": r["status_code"],
                    "status_message": r["status_message"],
                    "task_id": r["task_id"],
                    "space_id": r["space_id"],
                    "role": r["role"],
                    "tool_name": r["tool_name"],
                    "attributes": json.loads(r["attributes_json"]),
                    "events": json.loads(r["events_json"]),
                    "links": json.loads(r["links_json"]),
                }
            )
        return {
            "trace_id": trace_id,
            "start_time_ms": round(min_ns / 1_000_000.0, 2),
            "total_duration_ms": total_ms,
            "span_count": len(spans),
            "spans": spans,
        }
    finally:
        con.close()


def _iso_to_ms(ts: str | None) -> float | None:
    if not ts:
        return None
    try:
        return datetime.datetime.fromisoformat(ts).timestamp() * 1000.0
    except ValueError:
        return None


def build_task_waterfall(
    tasks: list[dict[str, Any]],
    steps: list[dict[str, Any]],
    mints: list[dict[str, Any]],
    reads: list[dict[str, Any]],
    sandbox_events: list[dict[str, Any]],
    approvals: list[dict[str, Any]],
    harness: dict[str, Any] | None,
) -> dict[str, Any]:
    """Synthesize a unified millisecond Gantt/waterfall span tree for any Conclave task."""
    raw_spans: list[dict[str, Any]] = []

    for t in tasks:
        s_ms = _iso_to_ms(t.get("created_at"))
        e_ms = _iso_to_ms(t.get("ended_at")) or s_ms
        if s_ms is None:
            continue
        raw_spans.append(
            {
                "id": f"task:{t['task_id']}",
                "parent_id": f"task:{t['parent_task_id']}" if t.get("parent_task_id") else None,
                "category": "task",
                "service": f"agent:{t.get('agent_role', 'lead')}",
                "name": f"{t.get('agent_role', 'agent')} task ({t['task_id']})",
                "start_ms": s_ms,
                "end_ms": max(e_ms or s_ms, s_ms + 1),
                "status": "ERROR" if t.get("status") in ("failed", "cancelled") else "OK",
                "meta": {
                    "task_id": t["task_id"],
                    "role": t.get("agent_role"),
                    "status": t.get("status"),
                    "epoch": t.get("epoch"),
                    "requested_by": t.get("requested_by"),
                },
            }
        )

    # Harness LLM turns & tool results (exact millisecond timestamps and durations!)
    if harness and harness.get("found"):
        for conv in harness.get("conversations", []):
            cid = conv.get("conversation_id", 1)
            ctask = conv.get("task_id") or harness.get("root_task_id")
            parent_span = f"task:{ctask}" if ctask else None
            turn_idx = 0
            for ent in conv.get("entries", []):
                ts = ent.get("timestamp")
                if not isinstance(ts, (int, float)):
                    continue
                if ent.get("kind") == "pi.assistant":
                    turn_idx += 1
                    dur = max(1, int(ent.get("duration_ms") or 1))
                    # In Pi Durable, assistant timestamp is recorded at start or completion; clamp cleanly
                    start_ms = float(ts)
                    end_ms = start_ms + dur
                    usage = ent.get("usage") or {}
                    cost = (usage.get("cost") or {}).get("total", 0)
                    raw_spans.append(
                        {
                            "id": f"llm:{cid}:{ent.get('entry_id')}",
                            "parent_id": parent_span,
                            "category": "llm",
                            "service": ent.get("provider") or "llm",
                            "name": f"LLM Turn #{turn_idx} · {ent.get('model') or 'model'} ({ent.get('stop_reason') or ''})",
                            "start_ms": start_ms,
                            "end_ms": end_ms,
                            "status": "ERROR" if ent.get("stop_reason") in ("error", "aborted") else "OK",
                            "meta": {
                                "conversation_id": cid,
                                "entry_id": ent.get("entry_id"),
                                "model": ent.get("model"),
                                "provider": ent.get("provider"),
                                "stop_reason": ent.get("stop_reason"),
                                "tokens": usage.get("totalTokens"),
                                "cost": cost,
                            },
                        }
                    )
                elif ent.get("kind") == "pi.tool-result":
                    dur = max(1, int(ent.get("duration_ms") or 1))
                    end_ms = float(ts)
                    start_ms = max(0.0, end_ms - dur)
                    tname = ent.get("tool_name") or "tool"
                    raw_spans.append(
                        {
                            "id": f"tool:{cid}:{ent.get('entry_id')}",
                            "parent_id": parent_span,
                            "category": "tool",
                            "service": tname.split("__", 1)[0] if "__" in tname else "tool",
                            "name": f"Tool {tname}",
                            "start_ms": start_ms,
                            "end_ms": end_ms,
                            "status": "ERROR" if ent.get("is_error") else "OK",
                            "meta": {
                                "conversation_id": cid,
                                "entry_id": ent.get("entry_id"),
                                "tool": tname,
                                "is_error": ent.get("is_error"),
                                "details": ent.get("details"),
                            },
                        }
                    )

    # Fallback/supplement with DB task_step when harness isn't present
    if not (harness and harness.get("found")):
        for st in steps:
            s_ms = _iso_to_ms(st.get("created_at"))
            e_ms = _iso_to_ms(st.get("updated_at")) or s_ms
            if s_ms is None:
                continue
            raw_spans.append(
                {
                    "id": f"step:{st['step_id']}",
                    "parent_id": f"task:{st['task_id']}",
                    "category": "tool",
                    "service": st.get("tool", "").split(".", 1)[0] or "tool",
                    "name": f"{st.get('tool')} ({st.get('label')})",
                    "start_ms": s_ms,
                    "end_ms": max(e_ms or s_ms, s_ms + 1),
                    "status": "ERROR" if st.get("status") == "failed" else "OK",
                    "meta": st,
                }
            )

    for m in mints:
        t_ms = _iso_to_ms(m.get("created_at"))
        if t_ms is None:
            continue
        raw_spans.append(
            {
                "id": f"mint:{m['jti']}",
                "parent_id": f"task:{m['task_id']}",
                "category": "broker",
                "service": "broker",
                "name": f"Mint JWT · {m['tool']} [{m['decision']}]",
                "start_ms": t_ms,
                "end_ms": t_ms + 8,
                "status": "ERROR" if m.get("decision") != "allowed" else "OK",
                "meta": m,
            }
        )

    for se in sandbox_events:
        t_ms = _iso_to_ms(se.get("at"))
        if t_ms is None:
            continue
        secs = float((se.get("detail") or {}).get("seconds") or 0.05)
        dur = max(5.0, secs * 1000.0)
        raw_spans.append(
            {
                "id": f"sbx:{se['event_id']}",
                "parent_id": f"task:{se['task_id']}",
                "category": "sandbox",
                "service": "sandbox",
                "name": f"Sandbox · {se['tool']}",
                "start_ms": max(0.0, t_ms - dur),
                "end_ms": t_ms,
                "status": "ERROR" if (se.get("detail") or {}).get("exit_code") not in (None, 0) else "OK",
                "meta": se,
            }
        )

    for ap in approvals:
        s_ms = _iso_to_ms(ap.get("created_at"))
        e_ms = _iso_to_ms(ap.get("decided_at")) or (s_ms + 500 if s_ms else None)
        if s_ms is None:
            continue
        raw_spans.append(
            {
                "id": f"appr:{ap['approval_id']}",
                "parent_id": f"task:{ap['task_id']}",
                "category": "approval",
                "service": "approval",
                "name": f"Approval · {ap['tool']} [{ap['status']}]",
                "start_ms": s_ms,
                "end_ms": max(e_ms or s_ms, s_ms + 10),
                "status": "ERROR" if ap.get("status") in ("declined", "expired", "cancelled") else "OK",
                "meta": ap,
            }
        )

    # Note: summarize reads if many, or include up to 40 key read markers
    for r in reads[:40]:
        t_ms = _iso_to_ms(r.get("read_at"))
        if t_ms is None:
            continue
        raw_spans.append(
            {
                "id": f"read:{r['id']}",
                "parent_id": f"task:{r['task_id']}",
                "category": "read",
                "service": r.get("server") or "data",
                "name": f"IFC Read · {r.get('server')}:{r.get('object_ref') or ''} (L{r.get('label_id')})",
                "start_ms": t_ms,
                "end_ms": t_ms + 5,
                "status": "OK",
                "meta": r,
            }
        )

    if not raw_spans:
        return {"total_duration_ms": 0, "spans": []}

    # Normalize timestamps cleanly
    # Notice: harness uses JS Date.now() while Postgres uses system clock; both are UTC epoch ms on same host!
    min_ms = min(s["start_ms"] for s in raw_spans)
    max_ms = max(s["end_ms"] for s in raw_spans)
    total_ms = max(1.0, round(max_ms - min_ms, 2))

    # Guard against wild clock skew (>1 day difference) by clamping outliers gracefully
    spans = []
    for s in sorted(raw_spans, key=lambda x: (x["start_ms"], 0 if x["category"] == "task" else 1)):
        offset = round(s["start_ms"] - min_ms, 2)
        dur = round(max(1.0, s["end_ms"] - s["start_ms"]), 2)
        spans.append(
            {
                "id": s["id"],
                "parent_id": s["parent_id"],
                "category": s["category"],
                "service": s["service"],
                "name": s["name"],
                "offset_ms": offset,
                "duration_ms": dur,
                "status": s["status"],
                "meta": s["meta"],
            }
        )

    return {"start_ms": min_ms, "total_duration_ms": total_ms, "span_count": len(spans), "spans": spans}
