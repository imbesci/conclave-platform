"""FastAPI backend for Conclave Observatory — Platform Owner Investigation Console."""

from __future__ import annotations

import argparse
import asyncio
import gzip
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import audit as audit_mod
from . import db as db_mod
from . import guard, sandbox_mod, temporal_mod
from . import harness as harness_mod
from . import logs as logs_mod
from . import system as system_mod
from . import traces as traces_mod
from .config import CONCLAVE_DATABASES, LOGS_DIR, OBS_HOST, OBS_PORT, safe_resolve_under

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(title="Conclave Observatory", docs_url="/api/docs", openapi_url="/api/openapi.json")
app.add_middleware(guard.Guard)


@app.get("/healthz")
def healthz() -> dict[str, Any]:
    return {"ok": True, "service": "conclave-observatory"}


# ---------------------------------------------------------------------------
# OTLP/HTTP Trace Receiver (supports both Node JSON & Python Protobuf)
# ---------------------------------------------------------------------------
@app.post("/v1/traces")
async def otlp_ingest_traces(request: Request) -> JSONResponse:
    body = await request.body()
    if request.headers.get("content-encoding", "").lower() == "gzip":
        body = gzip.decompress(body)
    ct = request.headers.get("content-type", "application/json")
    try:
        count = await asyncio.to_thread(traces_mod.ingest_otlp_payload, body, ct)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"invalid OTLP trace payload: {exc}") from exc
    return JSONResponse({"partialSuccess": {}, "ingestedSpans": count})


# ---------------------------------------------------------------------------
# Overview & Command Center
# ---------------------------------------------------------------------------
@app.get("/api/overview")
async def api_overview() -> dict[str, Any]:
    services_task = asyncio.create_task(system_mod.get_services_health())

    def _collect_sync() -> dict[str, Any]:
        task_counts = db_mod.query_all(
            "conclave_app",
            "SELECT status, count(*) AS cnt FROM task GROUP BY status",
        )
        task_by_status = {r["status"]: r["cnt"] for r in task_counts}
        total_tasks = sum(task_by_status.values())

        task_hourly = db_mod.query_all(
            "conclave_app",
            """
            SELECT date_trunc('hour', created_at) AS bucket,
                   count(*) FILTER (WHERE status = 'done') AS done,
                   count(*) FILTER (WHERE status = 'failed') AS failed,
                   count(*) FILTER (WHERE status = 'cancelled') AS cancelled,
                   count(*) FILTER (WHERE status = 'running') AS running
            FROM task
            WHERE created_at >= now() - interval '48 hours'
            GROUP BY 1
            ORDER BY 1 ASC
            """,
        )

        mint_summary = db_mod.query_all(
            "conclave_app",
            "SELECT decision, count(*) AS cnt FROM token_mint_log GROUP BY decision",
        )
        mint_by_decision = {r["decision"]: r["cnt"] for r in mint_summary}

        top_tools = db_mod.query_all(
            "conclave_app",
            """
            SELECT tool,
                   count(*) FILTER (WHERE decision = 'allowed') AS allowed,
                   count(*) FILTER (WHERE decision != 'allowed') AS denied
            FROM token_mint_log
            GROUP BY tool
            ORDER BY (count(*)) DESC
            LIMIT 12
            """,
        )

        audit_summary = db_mod.query_one(
            "conclave_app",
            """
            SELECT count(*) AS total_events,
                   count(*) FILTER (WHERE NOT exported) AS pending_export,
                   max(recorded_at) AS latest_event_at
            FROM audit_event
            """,
        ) or {}
        audit_streams = db_mod.query_all(
            "conclave_app",
            """
            SELECT stream, count(*) AS cnt
            FROM audit_event
            GROUP BY stream
            ORDER BY cnt DESC
            LIMIT 10
            """,
        )

        approvals_pending = db_mod.query_scalar(
            "conclave_app", "SELECT count(*) FROM approval WHERE status = 'pending'"
        )
        wall_crossings_active = db_mod.query_scalar(
            "conclave_app",
            "SELECT count(*) FROM wall_crossing WHERE status = 'approved' AND (expires_at IS NULL OR expires_at > now())",
        )
        platform_cfg = db_mod.query_one(
            "conclave_app", "SELECT * FROM platform_config ORDER BY version DESC LIMIT 1"
        )
        active_sandboxes = db_mod.query_scalar(
            "conclave_sandbox", "SELECT count(*) FROM sandbox WHERE status = 'active'"
        )
        warm_sandboxes = db_mod.query_scalar(
            "conclave_sandbox", "SELECT count(*) FROM sandbox WHERE status = 'ready'"
        )
        open_sessions = (
            db_mod.query_scalar(
                "conclave_sandbox",
                "SELECT count(*) FROM sandbox_session WHERE state NOT IN ('closing', 'closed', 'failed')",
            )
            if sandbox_mod.has_sessions_table()
            else 0
        )
        outbox_queued = db_mod.query_scalar(
            "conclave_actions", "SELECT count(*) FROM outbox WHERE status = 'queued'"
        )
        outbox_failed = db_mod.query_scalar(
            "conclave_actions", "SELECT count(*) FROM outbox WHERE status = 'failed'"
        )
        running_tasks = db_mod.query_all(
            "conclave_app",
            """
            SELECT t.task_id, t.root_task_id, t.space_id, s.name AS space_name, t.requested_by,
                   t.agent_role, t.status, t.created_at
            FROM task t
            LEFT JOIN space s ON s.space_id = t.space_id
            WHERE t.status = 'running'
            ORDER BY t.created_at DESC
            LIMIT 15
            """,
        )
        recent_tasks = db_mod.query_all(
            "conclave_app",
            """
            SELECT t.task_id, t.root_task_id, t.parent_task_id, t.space_id, s.name AS space_name,
                   s.kind AS space_kind, t.requested_by, t.agent_role, t.status, t.created_at, t.ended_at,
                   ROUND(EXTRACT(EPOCH FROM (COALESCE(t.ended_at, now()) - t.created_at))::numeric, 2)::float AS duration_secs
            FROM task t
            LEFT JOIN space s ON s.space_id = t.space_id
            ORDER BY t.created_at DESC
            LIMIT 15
            """,
        )
        for rt in recent_tasks:
            hs = harness_mod.get_task_harness_summary(rt["root_task_id"])
            if hs:
                rt["model"] = hs["primary_model"]
                rt["cost"] = hs["total_cost"]
                rt["tokens"] = hs["total_tokens"]
                rt["prompt"] = hs["first_prompt"]

        recent_denials = db_mod.query_all(
            "conclave_app",
            "SELECT * FROM token_mint_log WHERE decision != 'allowed' ORDER BY created_at DESC LIMIT 8",
        )
        llm = harness_mod.get_global_llm_analytics()
        log_errors = logs_mod.recent_error_summary()
        head_anchor = audit_mod.read_head_anchor()
        storage = system_mod.get_storage_usage()
        tailscale = system_mod.get_tailscale_status()
        otlp_info = traces_mod.list_otlp_traces(limit=1)
        dbs = db_mod.get_databases_overview()
        temporal_metrics = temporal_mod.get_temporal_metrics()

        return {
            "kpis": {
                "total_tasks": total_tasks,
                "task_by_status": task_by_status,
                "running_tasks": task_by_status.get("running", 0),
                "tokens_allowed": mint_by_decision.get("allowed", 0),
                "tokens_denied": sum(v for k, v in mint_by_decision.items() if k != "allowed"),
                "approvals_pending": approvals_pending or 0,
                "wall_crossings_active": wall_crossings_active or 0,
                "active_sandboxes": active_sandboxes or 0,
                "warm_sandboxes": warm_sandboxes or 0,
                "open_sessions": open_sessions or 0,
                "outbox_queued": outbox_queued or 0,
                "outbox_failed": outbox_failed or 0,
                "audit_total": audit_summary.get("total_events", 0),
                "audit_pending": audit_summary.get("pending_export", 0),
                "audit_head_seq": head_anchor.get("batch_seq") if head_anchor else 0,
                "otlp_spans": otlp_info.get("total_spans", 0),
                "actions_frozen": bool((platform_cfg or {}).get("actions_frozen")),
            },
            "platform_config": platform_cfg,
            "llm": llm,
            "charts": {
                "task_hourly": task_hourly,
                "top_tools": top_tools,
                "audit_streams": audit_streams,
            },
            "running_tasks": running_tasks,
            "recent_tasks": recent_tasks,
            "recent_denials": recent_denials,
            "log_errors": log_errors,
            "storage": storage,
            "databases": [
                {
                    "name": d["name"],
                    "size_bytes": d["size_bytes"],
                    "active_connections": d["active_connections"],
                    "table_count": d["table_count"],
                }
                for d in dbs
            ],
            "temporal_metrics": temporal_metrics,
            "tailscale": tailscale,
        }

    data = await asyncio.to_thread(_collect_sync)
    services = await services_task
    healthy_cnt = sum(1 for s in services if s["status"] == "healthy")
    data["services"] = services
    data["kpis"]["services_healthy"] = healthy_cnt
    data["kpis"]["services_total"] = len(services)
    return data


# ---------------------------------------------------------------------------
# Global Omni-Search (Cmd+K)
# ---------------------------------------------------------------------------
@app.get("/api/search")
async def api_search(q: str = Query(..., min_length=1, max_length=200)) -> dict[str, Any]:
    term = q.strip()
    like = f"%{term}%"

    def _run() -> dict[str, Any]:
        tasks = db_mod.query_all(
            "conclave_app",
            """
            SELECT t.task_id, t.root_task_id, t.agent_role, t.status, t.requested_by, t.space_id,
                   s.name AS space_name, t.created_at
            FROM task t
            LEFT JOIN space s ON s.space_id = t.space_id
            WHERE t.task_id ILIKE %s OR t.root_task_id ILIKE %s OR t.requested_by ILIKE %s
               OR t.agent_role ILIKE %s OR s.name ILIKE %s
            ORDER BY t.created_at DESC
            LIMIT 15
            """,
            (like, like, like, like, like),
        )
        spaces = db_mod.query_all(
            "conclave_app",
            """
            SELECT space_id, kind, name, current_epoch, created_by, created_at
            FROM space
            WHERE space_id ILIKE %s OR name ILIKE %s OR created_by ILIKE %s
            ORDER BY created_at DESC
            LIMIT 12
            """,
            (like, like, like),
        )
        principals = db_mod.query_all(
            "conclave_app",
            """
            SELECT principal_id, display_name, barrier, active, is_compliance, is_service
            FROM principal
            WHERE principal_id ILIKE %s OR display_name ILIKE %s
            LIMIT 10
            """,
            (like, like),
        )
        artifacts = db_mod.query_all(
            "conclave_app",
            """
            SELECT artifact_id, space_id, task_id, name, title, kind, size_bytes, created_at
            FROM artifact
            WHERE artifact_id ILIKE %s OR name ILIKE %s OR COALESCE(title, '') ILIKE %s
            ORDER BY created_at DESC
            LIMIT 12
            """,
            (like, like, like),
        )
        approvals = db_mod.query_all(
            "conclave_app",
            """
            SELECT approval_id, task_id, approver, tool, status, created_at
            FROM approval
            WHERE approval_id ILIKE %s OR task_id ILIKE %s OR tool ILIKE %s OR approver ILIKE %s
            ORDER BY created_at DESC
            LIMIT 12
            """,
            (like, like, like, like),
        )
        sandboxes = db_mod.query_all(
            "conclave_sandbox",
            """
            SELECT sandbox_id, root_task_id, space_id, backend, status, last_used_at
            FROM sandbox
            WHERE sandbox_id ILIKE %s OR COALESCE(root_task_id, '') ILIKE %s OR COALESCE(space_id, '') ILIKE %s
            ORDER BY last_used_at DESC
            LIMIT 10
            """,
            (like, like, like),
        )
        sandbox_sessions = (
            db_mod.query_all(
                "conclave_sandbox",
                """
                SELECT session_id, scope_key, space_id, epoch, state, sandbox_id, started_by, last_used_at
                FROM sandbox_session
                WHERE session_id ILIKE %s OR scope_key ILIKE %s OR space_id ILIKE %s OR started_by ILIKE %s
                ORDER BY last_used_at DESC
                LIMIT 10
                """,
                (like, like, like, like),
            )
            if sandbox_mod.has_sessions_table()
            else []
        )
        mints = db_mod.query_all(
            "conclave_app",
            """
            SELECT jti, task_id, tool, decision, reason, created_at
            FROM token_mint_log
            WHERE jti ILIKE %s OR task_id ILIKE %s OR tool ILIKE %s OR COALESCE(reason, '') ILIKE %s
            ORDER BY created_at DESC
            LIMIT 10
            """,
            (like, like, like, like),
        )
        audit_hits = db_mod.query_all(
            "conclave_app",
            """
            SELECT seq, stream, record_id, op, recorded_at
            FROM audit_event
            WHERE record_id ILIKE %s OR stream ILIKE %s
            ORDER BY seq DESC
            LIMIT 12
            """,
            (like, like),
        )
        log_hits = logs_mod.search_logs(query=term, hide_health=True, limit=25, max_scan_mb=4)
        return {
            "query": term,
            "tasks": tasks,
            "spaces": spaces,
            "principals": principals,
            "artifacts": artifacts,
            "approvals": approvals,
            "sandboxes": sandboxes,
            "sandbox_sessions": sandbox_sessions,
            "mints": mints,
            "audit_events": audit_hits,
            "logs": log_hits["entries"],
        }

    return await asyncio.to_thread(_run)


# ---------------------------------------------------------------------------
# Logs Explorer & Live SSE Tailer
# ---------------------------------------------------------------------------
@app.get("/api/logs/files")
def api_log_files() -> dict[str, Any]:
    return {"files": logs_mod.list_log_files()}


@app.get("/api/logs/search")
async def api_logs_search(
    services: str = Query(default=""),
    q: str = Query(default=""),
    regex: bool = Query(default=False),
    levels: str = Query(default=""),
    hide_health: bool = Query(default=True),
    http_errors_only: bool = Query(default=False),
    limit: int = Query(default=350, ge=1, le=2000),
    max_scan_mb: int = Query(default=12, ge=1, le=64),
    context: int = Query(default=0, ge=0, le=10),
) -> dict[str, Any]:
    svc_list = [s.strip() for s in services.split(",") if s.strip()] or None
    lvl_list = [lv.strip() for lv in levels.split(",") if lv.strip()] or None
    try:
        return await asyncio.to_thread(
            logs_mod.search_logs,
            svc_list,
            q,
            regex,
            lvl_list,
            hide_health,
            http_errors_only,
            limit,
            max_scan_mb,
            context,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/logs/stream")
async def api_logs_stream(
    services: str = Query(default=""),
    q: str = Query(default=""),
    hide_health: bool = Query(default=True),
    initial: int = Query(default=80, ge=0, le=500),
) -> StreamingResponse:
    svc_list = [s.strip() for s in services.split(",") if s.strip()] or None
    gen = logs_mod.stream_logs_sse(svc_list, q, hide_health, initial)
    return StreamingResponse(
        gen,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/logs/download/{service}")
def api_logs_download(service: str, tail_kb: int = Query(default=1024, ge=16, le=16384)) -> PlainTextResponse:
    try:
        p = safe_resolve_under(LOGS_DIR, f"{service}.log")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid service") from exc
    if not p.is_file():
        raise HTTPException(status_code=404, detail="log file not found")
    data, _ = logs_mod._read_tail_bytes(p, tail_kb * 1024)
    return PlainTextResponse(
        data.decode("utf-8", errors="replace"),
        headers={"Content-Disposition": f'attachment; filename="{service}.log"'},
    )


# ---------------------------------------------------------------------------
# Tasks & Deep X-Ray Inspector
# ---------------------------------------------------------------------------
@app.get("/api/tasks")
async def api_tasks(
    status: str = Query(default=""),
    role: str = Query(default=""),
    requester: str = Query(default=""),
    space_id: str = Query(default=""),
    root_only: bool = Query(default=False),
    q: str = Query(default=""),
    limit: int = Query(default=80, ge=1, le=300),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    def _run() -> dict[str, Any]:
        where = ["1=1"]
        params: list[Any] = []
        if status:
            where.append("t.status = %s")
            params.append(status)
        if role:
            where.append("t.agent_role = %s")
            params.append(role)
        if requester:
            where.append("t.requested_by = %s")
            params.append(requester)
        if space_id:
            where.append("t.space_id = %s")
            params.append(space_id)
        if root_only:
            where.append("t.parent_task_id IS NULL")
        if q:
            like = f"%{q}%"
            where.append(
                "(t.task_id ILIKE %s OR t.root_task_id ILIKE %s OR t.space_id ILIKE %s OR COALESCE(s.name, '') ILIKE %s OR t.requested_by ILIKE %s)"
            )
            params.extend([like, like, like, like, like])

        where_sql = " AND ".join(where)
        total = db_mod.query_scalar(
            "conclave_app",
            f"SELECT count(*) FROM task t LEFT JOIN space s ON s.space_id = t.space_id WHERE {where_sql}",
            params,
        )
        rows = db_mod.query_all(
            "conclave_app",
            f"""
            SELECT t.task_id, t.root_task_id, t.parent_task_id, t.space_id, s.name AS space_name,
                   s.kind AS space_kind, t.epoch, t.requested_by, t.agent_role, t.agent_version,
                   t.status, t.created_at, t.ended_at,
                   ROUND(EXTRACT(EPOCH FROM (COALESCE(t.ended_at, now()) - t.created_at))::numeric, 2)::float AS duration_secs,
                   (SELECT count(*) FROM task c WHERE c.root_task_id = t.root_task_id AND c.parent_task_id IS NOT NULL) AS child_count,
                   (SELECT count(*) FROM read_log r WHERE r.task_id = t.task_id) AS read_count,
                   (SELECT count(*) FROM token_mint_log m WHERE m.task_id = t.task_id) AS mint_count,
                   (SELECT count(*) FROM token_mint_log m WHERE m.task_id = t.task_id AND m.decision != 'allowed') AS denied_count
            FROM task t
            LEFT JOIN space s ON s.space_id = t.space_id
            WHERE {where_sql}
            ORDER BY t.created_at DESC
            LIMIT %s OFFSET %s
            """,
            [*params, limit, offset],
        )

        # Enrich with agent step counts and harness LLM summary
        root_ids = list({r["root_task_id"] for r in rows})
        step_map: dict[str, dict[str, int]] = {}
        if root_ids:
            srows = db_mod.query_all(
                "conclave_agents",
                """
                SELECT task_id,
                       count(*) AS steps,
                       count(*) FILTER (WHERE status = 'failed') AS failed_steps
                FROM task_step
                WHERE root_task_id = ANY(%s)
                GROUP BY task_id
                """,
                (root_ids,),
            )
            step_map = {s["task_id"]: s for s in srows}

        for r in rows:
            st = step_map.get(r["task_id"], {})
            r["step_count"] = st.get("steps", 0)
            r["failed_steps"] = st.get("failed_steps", 0)
            hs = harness_mod.get_task_harness_summary(r["root_task_id"])
            if hs:
                r["has_harness"] = True
                r["model"] = hs["primary_model"]
                r["provider"] = hs["primary_provider"]
                r["turns"] = hs["turns"]
                r["total_tokens"] = hs["total_tokens"]
                r["total_cost"] = hs["total_cost"]
                r["first_prompt"] = hs["first_prompt"]
            else:
                r["has_harness"] = False

        facets = {
            "roles": [
                r["agent_role"]
                for r in db_mod.query_all("conclave_app", "SELECT DISTINCT agent_role FROM task ORDER BY agent_role")
            ],
            "requesters": [
                r["requested_by"]
                for r in db_mod.query_all("conclave_app", "SELECT DISTINCT requested_by FROM task ORDER BY requested_by")
            ],
        }
        return {"total": total, "limit": limit, "offset": offset, "facets": facets, "tasks": rows}

    return await asyncio.to_thread(_run)


@app.get("/api/tasks/{task_id}")
async def api_task_detail(task_id: str) -> dict[str, Any]:
    def _run() -> dict[str, Any]:
        task = db_mod.query_one("conclave_app", "SELECT * FROM task WHERE task_id = %s", (task_id,))
        if not task:
            raise HTTPException(status_code=404, detail=f"task not found: {task_id}")
        root_id = task["root_task_id"]

        family = db_mod.query_all(
            "conclave_app",
            """
            SELECT t.*,
                   ROUND(EXTRACT(EPOCH FROM (COALESCE(t.ended_at, now()) - t.created_at))::numeric, 2)::float AS duration_secs
            FROM task t
            WHERE t.root_task_id = %s
            ORDER BY t.created_at ASC
            """,
            (root_id,),
        )
        family_ids = [t["task_id"] for t in family]

        space = db_mod.query_one("conclave_app", "SELECT * FROM space WHERE space_id = %s", (task["space_id"],))
        epoch = db_mod.query_one(
            "conclave_app",
            "SELECT * FROM epoch WHERE space_id = %s AND epoch = %s",
            (task["space_id"], task["epoch"]),
        )
        labels = db_mod.load_label_map()

        messages = db_mod.query_all(
            "conclave_app",
            "SELECT * FROM message WHERE task_id = ANY(%s) ORDER BY created_at ASC",
            (family_ids,),
        )
        reads = db_mod.query_all(
            "conclave_app",
            "SELECT * FROM read_log WHERE root_task_id = %s ORDER BY read_at ASC LIMIT 500",
            (root_id,),
        )
        for r in reads:
            lbl = labels.get(int(r["label_id"]))
            r["label_display"] = lbl["display"] if lbl else f"L{r['label_id']}"

        mints = db_mod.query_all(
            "conclave_app",
            "SELECT * FROM token_mint_log WHERE task_id = ANY(%s) ORDER BY created_at ASC LIMIT 500",
            (family_ids,),
        )
        approvals = db_mod.query_all(
            "conclave_app",
            "SELECT * FROM approval WHERE task_id = ANY(%s) ORDER BY created_at ASC",
            (family_ids,),
        )
        artifacts = db_mod.query_all(
            "conclave_app",
            """
            SELECT artifact_id, space_id, epoch, task_id, label_ids, kind, name, title,
                   size_bytes, page_count, version, render_mode, content_sha256, created_at
            FROM artifact
            WHERE task_id = ANY(%s)
            ORDER BY created_at ASC
            """,
            (family_ids,),
        )
        steps = db_mod.query_all(
            "conclave_agents",
            """
            SELECT *, ROUND(EXTRACT(EPOCH FROM (updated_at - created_at))::numeric, 3)::float AS duration_secs
            FROM task_step
            WHERE root_task_id = %s
            ORDER BY created_at ASC
            """,
            (root_id,),
        )
        parked = db_mod.query_all(
            "conclave_agents",
            "SELECT * FROM parked_call WHERE workflow_id = %s ORDER BY created_at ASC",
            (f"conclave-task-{root_id}",),
        )
        steers = db_mod.query_all(
            "conclave_agents",
            "SELECT * FROM task_steer WHERE root_task_id = %s ORDER BY created_at ASC",
            (root_id,),
        )
        lease = db_mod.query_one(
            "conclave_agents", "SELECT * FROM harness_lease WHERE root_task_id = %s", (root_id,)
        )
        sandbox_sessions = sandbox_mod.list_sessions_for_task(root_id)
        session_sbx_ids = [s["sandbox_id"] for s in sandbox_sessions if s.get("sandbox_id")]
        sandboxes = db_mod.query_all(
            "conclave_sandbox",
            "SELECT * FROM sandbox WHERE root_task_id = %s OR sandbox_id = ANY(%s) ORDER BY created_at ASC",
            (root_id, session_sbx_ids),
        )
        sbx_ids = [s["sandbox_id"] for s in sandboxes]
        sess_ids = [s["session_id"] for s in sandbox_sessions]
        sandbox_events = (
            db_mod.query_all(
                "conclave_sandbox",
                "SELECT * FROM sandbox_event WHERE sandbox_id = ANY(%s) OR task_id = ANY(%s) OR session_id = ANY(%s) ORDER BY at ASC",
                (sbx_ids, family_ids, sess_ids),
            )
            if (sbx_ids or sess_ids or family_ids)
            else []
        )
        outbox = db_mod.query_all(
            "conclave_actions",
            "SELECT * FROM outbox WHERE task_id = ANY(%s) ORDER BY created_at ASC",
            (family_ids,),
        )
        audit_events = db_mod.query_all(
            "conclave_app",
            """
            SELECT seq, stream, record_id, op, txid::text AS txid, exported, recorded_at, record
            FROM audit_event
            WHERE record_id = ANY(%s)
               OR record->>'task_id' = ANY(%s)
               OR record->>'root_task_id' = %s
            ORDER BY seq ASC
            LIMIT 250
            """,
            (family_ids, family_ids, root_id),
        )

        harness_data = harness_mod.parse_harness_transcript(root_id)
        waterfall = traces_mod.build_task_waterfall(
            family, steps, mints, reads, sandbox_events, approvals, harness_data
        )
        otlp_traces = traces_mod.list_otlp_traces(task_id=root_id, limit=10)
        log_hits = logs_mod.search_logs(query=root_id, hide_health=True, limit=120, max_scan_mb=8)

        permitted_labels = []
        if epoch and epoch.get("permitted_label_ids"):
            for lid in epoch["permitted_label_ids"]:
                lbl = labels.get(int(lid))
                permitted_labels.append({"label_id": lid, "display": lbl["display"] if lbl else f"L{lid}"})

        return {
            "task": task,
            "root_task_id": root_id,
            "temporal_workflow_id": f"conclave-task-{root_id}",
            "family": family,
            "space": space,
            "epoch": epoch,
            "permitted_labels": permitted_labels,
            "messages": messages,
            "steps": steps,
            "reads": reads,
            "mints": mints,
            "approvals": approvals,
            "artifacts": artifacts,
            "parked_calls": parked,
            "steers": steers,
            "lease": lease,
            "sandboxes": sandboxes,
            "sandbox_sessions": sandbox_sessions,
            "sandbox_events": sandbox_events,
            "outbox": outbox,
            "audit_events": audit_events,
            "harness": harness_data,
            "waterfall": waterfall,
            "otlp_traces": otlp_traces["traces"],
            "correlated_logs": log_hits["entries"],
        }

    return await asyncio.to_thread(_run)


# ---------------------------------------------------------------------------
# Distributed Traces (OTLP Collector + Synthesized Task Traces)
# ---------------------------------------------------------------------------
@app.get("/api/traces")
async def api_traces(
    service: str = Query(default=""),
    task_id: str = Query(default=""),
    errors_only: bool = Query(default=False),
    q: str = Query(default=""),
    limit: int = Query(default=60, ge=1, le=200),
) -> dict[str, Any]:
    def _run() -> dict[str, Any]:
        otlp = traces_mod.list_otlp_traces(
            service=service or None,
            task_id=task_id or None,
            errors_only=errors_only,
            q=q,
            limit=limit,
        )
        # Also provide synthesized recent root task traces so the Maze/Traces tab is always rich
        where = ["t.parent_task_id IS NULL"]
        params: list[Any] = []
        if task_id:
            where.append("t.root_task_id = %s")
            params.append(task_id)
        if errors_only:
            where.append("t.status IN ('failed', 'cancelled')")
        if q:
            like = f"%{q}%"
            where.append("(t.task_id ILIKE %s OR t.requested_by ILIKE %s OR COALESCE(s.name, '') ILIKE %s)")
            params.extend([like, like, like])
        synth_rows = db_mod.query_all(
            "conclave_app",
            f"""
            SELECT t.task_id, t.space_id, s.name AS space_name, t.requested_by, t.agent_role,
                   t.status, t.created_at, t.ended_at,
                   ROUND(EXTRACT(EPOCH FROM (COALESCE(t.ended_at, now()) - t.created_at))::numeric * 1000, 1)::float AS duration_ms,
                   (SELECT count(*) FROM task c WHERE c.root_task_id = t.task_id) AS task_nodes,
                   (SELECT count(*) FROM token_mint_log m WHERE m.task_id IN (SELECT task_id FROM task c WHERE c.root_task_id = t.task_id)) AS mint_count,
                   (SELECT count(*) FROM read_log r WHERE r.root_task_id = t.task_id) AS read_count
            FROM task t
            LEFT JOIN space s ON s.space_id = t.space_id
            WHERE {' AND '.join(where)}
            ORDER BY t.created_at DESC
            LIMIT %s
            """,
            [*params, limit],
        )
        for sr in synth_rows:
            hs = harness_mod.get_task_harness_summary(sr["task_id"])
            if hs:
                sr["turns"] = hs["turns"]
                sr["tool_calls"] = hs["tool_calls"]
                sr["tool_errors"] = hs["tool_errors"]
                sr["model"] = hs["primary_model"]
                sr["cost"] = hs["total_cost"]
                sr["prompt"] = hs["first_prompt"]
        return {
            "otlp": otlp,
            "otlp_endpoint": f"http://localhost:{OBS_PORT}",
            "synthesized_tasks": synth_rows,
        }

    return await asyncio.to_thread(_run)


@app.get("/api/traces/{trace_id}")
async def api_trace_detail(trace_id: str) -> dict[str, Any]:
    res = await asyncio.to_thread(traces_mod.get_otlp_trace, trace_id)
    if not res:
        raise HTTPException(status_code=404, detail="trace not found")
    return res


# ---------------------------------------------------------------------------
# WORM Audit Stream & Cryptographic Verifier
# ---------------------------------------------------------------------------
@app.get("/api/audit/events")
async def api_audit_events(
    stream: str = Query(default=""),
    op: str = Query(default=""),
    exported: str = Query(default=""),
    record_id: str = Query(default=""),
    q: str = Query(default=""),
    limit: int = Query(default=120, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    def _run() -> dict[str, Any]:
        where = ["1=1"]
        params: list[Any] = []
        if stream:
            where.append("stream = %s")
            params.append(stream)
        if op:
            where.append("op = %s")
            params.append(op)
        if exported in ("true", "false"):
            where.append("exported = %s")
            params.append(exported == "true")
        if record_id:
            where.append("record_id ILIKE %s")
            params.append(f"%{record_id}%")
        if q:
            where.append("record::text ILIKE %s")
            params.append(f"%{q}%")
        where_sql = " AND ".join(where)
        total = db_mod.query_scalar("conclave_app", f"SELECT count(*) FROM audit_event WHERE {where_sql}", params)
        rows = db_mod.query_all(
            "conclave_app",
            f"""
            SELECT seq, stream, record_id, op, txid::text AS txid, exported, recorded_at, record
            FROM audit_event
            WHERE {where_sql}
            ORDER BY seq DESC
            LIMIT %s OFFSET %s
            """,
            [*params, limit, offset],
        )
        streams = db_mod.query_all(
            "conclave_app",
            "SELECT stream, count(*) AS cnt FROM audit_event GROUP BY stream ORDER BY cnt DESC",
        )
        return {"total": total, "limit": limit, "offset": offset, "streams": streams, "events": rows}

    return await asyncio.to_thread(_run)


@app.get("/api/audit/exports")
async def api_audit_exports() -> dict[str, Any]:
    def _run() -> dict[str, Any]:
        rows = db_mod.query_all("conclave_app", "SELECT * FROM audit_export ORDER BY batch_seq DESC LIMIT 200")
        head = audit_mod.read_head_anchor()
        return {"head_anchor": head, "exports": rows}

    return await asyncio.to_thread(_run)


@app.get("/api/audit/verify")
async def api_audit_verify() -> dict[str, Any]:
    return await asyncio.to_thread(audit_mod.verify_worm_chain)


@app.get("/api/audit/exports/{export_id}")
async def api_audit_export_bundle(
    export_id: str,
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(audit_mod.read_export_bundle, export_id, limit, offset)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Security, IFC Labels, Broker, Governance & Runtime Config
# ---------------------------------------------------------------------------
@app.get("/api/security")
async def api_security(
    decision: str = Query(default=""),
    tool: str = Query(default=""),
    mint_limit: int = Query(default=120, ge=1, le=500),
) -> dict[str, Any]:
    def _run() -> dict[str, Any]:
        m_where = ["1=1"]
        m_params: list[Any] = []
        if decision:
            m_where.append("decision = %s")
            m_params.append(decision)
        if tool:
            m_where.append("tool ILIKE %s")
            m_params.append(f"%{tool}%")
        mints = db_mod.query_all(
            "conclave_app",
            f"SELECT * FROM token_mint_log WHERE {' AND '.join(m_where)} ORDER BY created_at DESC LIMIT %s",
            [*m_params, mint_limit],
        )
        mint_stats = db_mod.query_all(
            "conclave_app",
            "SELECT decision, tool, count(*) AS cnt FROM token_mint_log GROUP BY decision, tool ORDER BY cnt DESC LIMIT 40",
        )
        labels = list(db_mod.load_label_map().values())
        principals = db_mod.query_all("conclave_app", "SELECT * FROM principal ORDER BY principal_id")
        pgroups = db_mod.query_all("conclave_app", "SELECT * FROM principal_group ORDER BY principal_id, group_id")
        proles = db_mod.query_all("conclave_app", "SELECT * FROM principal_role ORDER BY principal_id, role")
        groups_by_p: dict[str, list[str]] = {}
        for g in pgroups:
            groups_by_p.setdefault(g["principal_id"], []).append(g["group_id"])
        roles_by_p: dict[str, list[dict[str, Any]]] = {}
        for r in proles:
            roles_by_p.setdefault(r["principal_id"], []).append(r)
        for p in principals:
            p["groups"] = groups_by_p.get(p["principal_id"], [])
            p["roles"] = roles_by_p.get(p["principal_id"], [])

        acg_groups = db_mod.query_all("conclave_app", "SELECT * FROM acg_group ORDER BY group_id")
        divisions = db_mod.query_all("conclave_app", "SELECT * FROM division ORDER BY division_id")
        entitlement_events = db_mod.query_all(
            "conclave_app", "SELECT * FROM entitlement_event ORDER BY received_at DESC LIMIT 100"
        )
        approvals = db_mod.query_all("conclave_app", "SELECT * FROM approval ORDER BY created_at DESC LIMIT 100")
        policies = db_mod.query_all(
            "conclave_app", "SELECT * FROM approval_policy ORDER BY updated_at DESC LIMIT 100"
        )
        wall_crossings = db_mod.query_all(
            "conclave_app", "SELECT * FROM wall_crossing ORDER BY created_at DESC LIMIT 80"
        )
        releases = db_mod.query_all(
            "conclave_app", "SELECT * FROM release_request ORDER BY created_at DESC LIMIT 80"
        )
        platform_configs = db_mod.query_all(
            "conclave_app", "SELECT * FROM platform_config ORDER BY version DESC LIMIT 40"
        )
        connectors = db_mod.query_all("conclave_app", "SELECT * FROM connector_config ORDER BY server_id")
        agent_defs = db_mod.query_all(
            "conclave_app", "SELECT * FROM agent_definition ORDER BY role, version DESC"
        )
        # Provider secret metadata ONLY (never ciphertext/nonce)
        secrets = db_mod.query_all(
            "conclave_app",
            "SELECT provider, key_hint, updated_by, updated_at FROM provider_secret ORDER BY provider",
        )
        return {
            "mints": mints,
            "mint_stats": mint_stats,
            "labels": labels,
            "principals": principals,
            "acg_groups": acg_groups,
            "divisions": divisions,
            "entitlement_events": entitlement_events,
            "approvals": approvals,
            "approval_policies": policies,
            "wall_crossings": wall_crossings,
            "release_requests": releases,
            "platform_configs": platform_configs,
            "connectors": connectors,
            "agent_definitions": agent_defs,
            "provider_secrets": secrets,
        }

    return await asyncio.to_thread(_run)


# ---------------------------------------------------------------------------
# Sandboxes & Workspace Code Browser
# ---------------------------------------------------------------------------
@app.get("/api/sandboxes")
async def api_sandboxes(
    status: str = Query(default=""),
    state: str = Query(default=""),
    limit: int = Query(default=100, ge=1, le=300),
) -> dict[str, Any]:
    rows, sessions = await asyncio.gather(
        asyncio.to_thread(sandbox_mod.list_sandboxes, status or None, limit),
        asyncio.to_thread(sandbox_mod.list_sessions, state or None, limit),
    )
    return {"sessions": sessions, "sandboxes": rows}


@app.get("/api/sandbox-sessions")
async def api_sandbox_sessions(
    state: str = Query(default=""), limit: int = Query(default=100, ge=1, le=300)
) -> dict[str, Any]:
    rows = await asyncio.to_thread(sandbox_mod.list_sessions, state or None, limit)
    return {"sessions": rows}


@app.get("/api/sandbox-sessions/{session_id}")
async def api_sandbox_session_detail(session_id: str) -> dict[str, Any]:
    detail = await asyncio.to_thread(sandbox_mod.get_session_detail, session_id)
    if not detail:
        raise HTTPException(status_code=404, detail="sandbox session not found")
    return detail


@app.get("/api/sandboxes/{sandbox_id}")
async def api_sandbox_detail(sandbox_id: str) -> dict[str, Any]:
    detail = await asyncio.to_thread(sandbox_mod.get_sandbox_detail, sandbox_id)
    if not detail:
        raise HTTPException(status_code=404, detail="sandbox not found")
    return detail


@app.get("/api/sandboxes/{sandbox_id}/file")
async def api_sandbox_file(sandbox_id: str, path: str = Query(..., min_length=1)) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(sandbox_mod.read_sandbox_file, sandbox_id, path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=f"file not found: {exc}") from exc


# ---------------------------------------------------------------------------
# Temporal Workflows, Durable Agent State, Outbox, Playbooks & Bridges
# ---------------------------------------------------------------------------
@app.get("/api/workflows")
async def api_workflows(wf_query: str = Query(default=""), limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
    def _run() -> dict[str, Any]:
        temporal_wfs = temporal_mod.list_temporal_workflows(limit=limit, query=wf_query)
        temporal_metrics = temporal_mod.get_temporal_metrics()
        durable = temporal_mod.get_durable_agent_state()
        outbound = temporal_mod.get_outbox_and_mailbox(limit=80)
        playbooks = db_mod.query_all("conclave_app", "SELECT * FROM playbook ORDER BY updated_at DESC LIMIT 80")
        playbook_runs = db_mod.query_all(
            "conclave_app", "SELECT * FROM playbook_run ORDER BY started_at DESC LIMIT 100"
        )
        bindings = db_mod.query_all(
            "conclave_app",
            """
            SELECT binding_id, space_id, provider, external_channel_id, external_channel_name,
                   post_agent_answers, post_approvals, enabled, created_by, created_at, updated_at, deleted_at
            FROM channel_binding
            ORDER BY updated_at DESC
            LIMIT 80
            """,
        )
        deliveries = db_mod.query_all(
            "conclave_app", "SELECT * FROM channel_delivery ORDER BY created_at DESC LIMIT 100"
        )
        return {
            "temporal": temporal_wfs,
            "temporal_metrics": temporal_metrics,
            "durable": durable,
            "outbox": outbound["outbox"],
            "mailbox": outbound["mailbox"],
            "playbooks": playbooks,
            "playbook_runs": playbook_runs,
            "channel_bindings": bindings,
            "channel_deliveries": deliveries,
        }

    return await asyncio.to_thread(_run)


@app.get("/api/workflows/temporal/{workflow_id:path}")
async def api_temporal_workflow_detail(workflow_id: str) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(temporal_mod.show_temporal_workflow, workflow_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Spaces, Epochs, Messages, Artifacts & Data Stores
# ---------------------------------------------------------------------------
@app.get("/api/spaces")
async def api_spaces(
    kind: str = Query(default=""),
    q: str = Query(default=""),
    limit: int = Query(default=100, ge=1, le=300),
) -> dict[str, Any]:
    def _run() -> dict[str, Any]:
        where = ["1=1"]
        params: list[Any] = []
        if kind:
            where.append("s.kind = %s")
            params.append(kind)
        if q:
            like = f"%{q}%"
            where.append("(s.space_id ILIKE %s OR s.name ILIKE %s OR s.created_by ILIKE %s)")
            params.extend([like, like, like])
        rows = db_mod.query_all(
            "conclave_app",
            f"""
            SELECT s.*,
                   (SELECT count(*) FROM space_member m WHERE m.space_id = s.space_id) AS member_count,
                   (SELECT count(*) FROM message msg WHERE msg.space_id = s.space_id) AS message_count,
                   (SELECT count(*) FROM task t WHERE t.space_id = s.space_id) AS task_count,
                   (SELECT count(*) FROM artifact a WHERE a.space_id = s.space_id) AS artifact_count
            FROM space s
            WHERE {' AND '.join(where)}
            ORDER BY s.created_at DESC
            LIMIT %s
            """,
            [*params, limit],
        )
        skills = db_mod.query_all("conclave_app", "SELECT * FROM skill ORDER BY updated_at DESC LIMIT 50")
        store1_cnt = db_mod.count_rows("conclave_store1", "record")
        docs_cnt = db_mod.count_rows("conclave_docs", "document")
        chunks_cnt = db_mod.count_rows("conclave_docs", "chunk")
        return {
            "spaces": rows,
            "skills": skills,
            "data_stores": {
                "store1_records": store1_cnt or 0,
                "docs_documents": docs_cnt or 0,
                "docs_chunks": chunks_cnt or 0,
            },
        }

    return await asyncio.to_thread(_run)


@app.get("/api/spaces/{space_id}")
async def api_space_detail(space_id: str) -> dict[str, Any]:
    def _run() -> dict[str, Any]:
        space = db_mod.query_one("conclave_app", "SELECT * FROM space WHERE space_id = %s", (space_id,))
        if not space:
            raise HTTPException(status_code=404, detail="space not found")
        labels = db_mod.load_label_map()
        members = db_mod.query_all(
            "conclave_app",
            """
            SELECT sm.*, p.display_name, p.barrier, p.active
            FROM space_member sm
            LEFT JOIN principal p ON p.principal_id = sm.principal_id
            WHERE sm.space_id = %s
            ORDER BY sm.joined_at ASC
            """,
            (space_id,),
        )
        epochs = db_mod.query_all(
            "conclave_app",
            "SELECT * FROM epoch WHERE space_id = %s ORDER BY epoch DESC LIMIT 40",
            (space_id,),
        )
        for ep in epochs:
            ep["permitted_labels_display"] = [
                labels[int(lid)]["display"] if int(lid) in labels else f"L{lid}"
                for lid in (ep.get("permitted_label_ids") or [])
            ]
        messages = db_mod.query_all(
            "conclave_app",
            "SELECT * FROM message WHERE space_id = %s ORDER BY created_at DESC LIMIT 100",
            (space_id,),
        )
        tasks = db_mod.query_all(
            "conclave_app",
            """
            SELECT task_id, root_task_id, parent_task_id, epoch, requested_by, agent_role, status, created_at, ended_at
            FROM task
            WHERE space_id = %s
            ORDER BY created_at DESC
            LIMIT 60
            """,
            (space_id,),
        )
        artifacts = db_mod.query_all(
            "conclave_app",
            """
            SELECT artifact_id, epoch, task_id, label_ids, kind, name, title, size_bytes,
                   page_count, version, render_mode, uploaded_by, created_at
            FROM artifact
            WHERE space_id = %s
            ORDER BY created_at DESC
            LIMIT 80
            """,
            (space_id,),
        )
        memories = db_mod.query_all(
            "conclave_app",
            "SELECT * FROM memory WHERE space_id = %s ORDER BY created_at DESC LIMIT 50",
            (space_id,),
        )
        return {
            "space": space,
            "members": members,
            "epochs": epochs,
            "messages": messages,
            "tasks": tasks,
            "artifacts": artifacts,
            "memories": memories,
        }

    return await asyncio.to_thread(_run)


# ---------------------------------------------------------------------------
# Read-Only Database & SQL Explorer
# ---------------------------------------------------------------------------
@app.get("/api/db/overview")
async def api_db_overview() -> dict[str, Any]:
    dbs, activity = await asyncio.gather(
        asyncio.to_thread(db_mod.get_databases_overview),
        asyncio.to_thread(db_mod.get_pg_activity),
    )
    return {"databases": dbs, "activity": activity, "templates": db_mod.SQL_TEMPLATES}


@app.get("/api/db/{db_name}/tables/{table_name}")
async def api_db_table(db_name: str, table_name: str) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(db_mod.get_table_schema, db_name, table_name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class SqlQueryRequest(BaseModel):
    db: str = "conclave_app"
    sql: str
    max_rows: int = 250


@app.post("/api/db/query")
async def api_db_query(req: SqlQueryRequest) -> dict[str, Any]:
    if req.db not in CONCLAVE_DATABASES:
        raise HTTPException(status_code=400, detail=f"unsupported database: {req.db}")
    try:
        return await asyncio.to_thread(db_mod.run_readonly_sql, req.db, req.sql, min(req.max_rows, 500))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"SQL error: {exc}") from exc


# ---------------------------------------------------------------------------
# Static SPA Hosting
# ---------------------------------------------------------------------------
if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
def spa_index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


def main() -> None:
    parser = argparse.ArgumentParser(description="Conclave Observatory server")
    parser.add_argument("--host", default=OBS_HOST)
    parser.add_argument("--port", type=int, default=OBS_PORT)
    args = parser.parse_args()
    guard.configure(args.host)
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
