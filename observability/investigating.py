from __future__ import annotations

from typing import Any

from observability.harness_files import summarize_harness
from observability.log_search import query_logs
from observability.sandbox_files import _SANDBOX_ID_RE
from observability.tempo import fetch_tempo_trace
from observability.trace_ids import normalize_trace_id
from observability.trace_rows import _safe_db_query, query_db_by_trace_id


def investigate_trace(raw_trace_id: str, *, include_db: bool = True, log_limit: int = 500) -> dict[str, Any]:
    """Assemble one unified causal timeline for a single W3C ``trace_id`` across spans, logs, DB, and harness."""
    tid = normalize_trace_id(raw_trace_id)
    tempo_ok, spans = fetch_tempo_trace(tid)
    logs = query_logs(trace_id=tid, limit=log_limit)
    db_errors: dict[str, str] = {}
    db_rows = query_db_by_trace_id(tid, errors=db_errors) if include_db else {}

    task_ids: set[str] = set()
    services: set[str] = set()
    for sp in spans:
        services.add(sp["service"])
        for k in ("conclave.task_id", "conclave.root_task_id"):
            val = sp.get("attributes", {}).get(k)
            if isinstance(val, str) and val:
                task_ids.add(val)
    for rec in logs:
        if rec.get("service"):
            services.add(str(rec["service"]))
        for k in ("task_id", "root_task_id"):
            val = rec.get(k)
            if isinstance(val, str) and val:
                task_ids.add(val)
    for group in db_rows.values():
        for r in group:
            for k in ("task_id", "root_task_id"):
                val = r.get(k)
                if isinstance(val, str) and val:
                    task_ids.add(val)

    harness_summaries: dict[str, dict[str, Any]] = {}
    for task_id in sorted(task_ids):
        if _SANDBOX_ID_RE.fullmatch(task_id):
            try:
                harness_summaries[task_id] = summarize_harness(task_id)
            except (FileNotFoundError, ValueError):
                pass

    timeline: list[dict[str, Any]] = []
    for sp in spans:
        timeline.append(
            {
                "ts": sp["start_ts"],
                "source": "span",
                "service": sp["service"],
                "span_id": sp["span_id"],
                "parent_span_id": sp["parent_span_id"],
                "name": sp["name"],
                "duration_ms": sp["duration_ms"],
                "status": sp["status"],
                **({"error": sp["error_message"]} if sp.get("error_message") else {}),
            }
        )
    for rec in logs:
        timeline.append(
            {
                "ts": rec.get("ts") or "",
                "source": "log",
                "service": rec.get("service") or "unknown",
                "level": rec.get("level") or "INFO",
                "span_id": rec.get("span_id"),
                **({"event": rec["event"]} if rec.get("event") else {}),
                "msg": rec.get("msg") or "",
                **({"http": rec["http"]} if rec.get("http") else {}),
                **({"error": rec["error"]} if rec.get("error") else {}),
            }
        )
    for tbl, rows in db_rows.items():
        for r in rows:
            ts = r.get("recorded_at") or r.get("occurred_at") or r.get("created_at") or ""
            timeline.append({"ts": str(ts), "source": f"db.{tbl}", "record": r})
    timeline.sort(key=lambda item: str(item.get("ts") or ""))

    error_count = sum(1 for rec in logs if str(rec.get("level", "")).upper() in ("ERROR", "CRITICAL")) + sum(
        1 for sp in spans if "ERROR" in str(sp.get("status", "")).upper()
    )
    return {
        "trace_id": tid,
        "xray_trace_id": f"1-{tid[:8]}-{tid[8:]}",
        "summary": {
            "tempo_available": tempo_ok,
            "services": sorted(services),
            "span_count": len(spans),
            "log_count": len(logs),
            "error_count": error_count,
            "task_ids": sorted(task_ids),
            "db_counts": {k: len(v) for k, v in db_rows.items()},
            **({"db_errors": db_errors} if db_errors else {}),
        },
        "timeline": timeline,
        "spans": spans,
        "logs": logs,
        "database": db_rows,
        "harness": harness_summaries,
    }


def investigate_task(task_id: str) -> dict[str, Any]:
    """Resolve a ``task_id`` to its W3C ``trace_id``(s) and return full correlated diagnostics."""
    rows = _safe_db_query(
        "conclave_app",
        "SELECT task_id, root_task_id, space_id, epoch, agent_role, purpose, status, trace_id, traceparent, created_at, ended_at "
        "FROM task WHERE task_id = %s OR root_task_id = %s ORDER BY created_at ASC LIMIT 50",
        (task_id, task_id),
    )
    task_logs = query_logs(task_id=task_id, limit=500)
    trace_ids: list[str] = []
    for r in rows:
        tid = r.get("trace_id")
        if tid and tid not in trace_ids:
            trace_ids.append(str(tid))
    for rec in task_logs:
        tid = rec.get("trace_id")
        if tid and tid not in trace_ids:
            trace_ids.append(str(tid))
    harness_info: dict[str, Any] | None = None
    if _SANDBOX_ID_RE.fullmatch(task_id):
        try:
            harness_info = summarize_harness(task_id)
        except (FileNotFoundError, ValueError):
            harness_info = None
    traces = [investigate_trace(tid) for tid in trace_ids[:5]]
    return {
        "task_id": task_id,
        "trace_ids": trace_ids,
        "tasks": rows,
        "harness": harness_info,
        "logs": task_logs,
        "traces": traces,
    }
