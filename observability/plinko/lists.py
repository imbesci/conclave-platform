from __future__ import annotations

from typing import Any

import psycopg

from observability import databases
from observability.plinko.harness_meta import _quick_harness_meta, _validate_task_id
from observability.settings import HARNESS_DIR


def _safe_query_all(db: str, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    try:
        return databases.query_all(db, sql, params)
    except (psycopg.Error, ValueError, OSError):
        return []


def _label_name_map() -> dict[int, str]:
    rows = _safe_query_all("conclave_app", "SELECT label_id, all_of, any_of FROM label")
    out: dict[int, str] = {}
    for r in rows:
        lid = r.get("label_id")
        if lid is None:
            continue
        parts = list(r.get("all_of") or []) + list(r.get("any_of") or [])
        out[int(lid)] = "+".join(str(x) for x in parts) if parts else "room-unlabeled"
    return out


def _shape_task_rows(
    query: str, space: str, space_id: str, only_with_harness: bool, cap, rows
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for r in rows:
        tid = str(r["task_id"])
        hm = _quick_harness_meta(tid)
        if only_with_harness and not hm["hasHarness"]:
            continue
        dur = r.get("duration_sec")
        items.append(
            {
                "taskId": tid,
                "spaceId": r.get("space_id"),
                "spaceName": str(r.get("space_name") or "Personal"),
                "spaceKind": str(r.get("space_kind") or "personal"),
                "agentRole": str(r.get("agent_role") or "lead"),
                "purpose": str(r.get("purpose") or "chat"),
                "status": str(r.get("status") or "unknown"),
                "requestedBy": str(r.get("requested_by") or ""),
                "traceId": r.get("trace_id"),
                "createdAt": r.get("created_at"),
                "endedAt": r.get("ended_at"),
                "durationSec": round(float(dur), 1) if isinstance(dur, (int, float)) else None,
                "childCount": int(r.get("child_count") or 0),
                "denyCount": int(r.get("deny_count") or 0),
                "approvalCount": int(r.get("approval_count") or 0),
                "artifactCount": int(r.get("artifact_count") or 0),
                **hm,
            }
        )
        if len(items) >= cap:
            break

    if not items and not rows and not space_id and not space and HARNESS_DIR.exists():
        dirs = sorted(
            (d for d in HARNESS_DIR.iterdir() if d.is_dir() and (d / "main.jsonl").is_file()),
            key=lambda d: (d / "main.jsonl").stat().st_mtime,
            reverse=True,
        )
        for d in dirs[:cap]:
            tid = d.name
            if query and query.lower() not in tid.lower():
                continue
            hm = _quick_harness_meta(tid)
            items.append(
                {
                    "taskId": tid,
                    "spaceId": None,
                    "spaceName": "Local Harness",
                    "spaceKind": "local",
                    "agentRole": "lead",
                    "purpose": "chat",
                    "status": "done",
                    "requestedBy": "",
                    "traceId": None,
                    "createdAt": None,
                    "endedAt": None,
                    "durationSec": None,
                    "childCount": 0,
                    "denyCount": 0,
                    "approvalCount": 0,
                    "artifactCount": 0,
                    **hm,
                }
            )
    return items


def list_tasks(
    *,
    limit: int = 50,
    query: str = "",
    status: str = "",
    space: str = "",
    space_id: str = "",
    only_with_harness: bool = True,
) -> list[dict[str, Any]]:
    """Return recent Conclave root tasks enriched with subagent/policy/harness counts."""
    cap = max(1, min(int(limit), 200))
    clauses = ["t.parent_task_id IS NULL"]
    params: list[Any] = []
    if space_id:
        sid = _validate_task_id(space_id)
        clauses.append("t.space_id = %s")
        params.append(sid)
    if status and status != "all":
        clauses.append("t.status = %s")
        params.append(status)
    if space:
        clauses.append("(s.name ILIKE %s OR t.space_id ILIKE %s)")
        params.extend([f"%{space}%", f"%{space}%"])
    if query:
        clauses.append(
            "(t.task_id ILIKE %s OR s.name ILIKE %s OR t.space_id ILIKE %s OR t.purpose ILIKE %s OR t.requested_by ILIKE %s)"
        )
        params.extend([f"%{query}%", f"%{query}%", f"%{query}%", f"%{query}%", f"%{query}%"])

    fetch_cap = min(300, cap * 3 if only_with_harness else cap)
    sql = f"""
        SELECT t.task_id, t.root_task_id, t.space_id,
               COALESCE(s.name, 'Personal') AS space_name,
               COALESCE(s.kind, 'personal') AS space_kind,
               t.agent_role, t.purpose, t.status, t.requested_by,
               t.created_at, t.ended_at, t.trace_id,
               EXTRACT(EPOCH FROM (COALESCE(t.ended_at, now()) - t.created_at))::float AS duration_sec,
               (SELECT count(*) FROM task c WHERE c.root_task_id = t.task_id AND c.task_id != t.task_id) AS child_count,
               (SELECT count(*) FROM token_mint_log m
                  WHERE m.task_id IN (SELECT task_id FROM task x WHERE x.root_task_id = t.task_id)
                    AND m.decision != 'allowed') AS deny_count,
               (SELECT count(*) FROM approval a
                  WHERE a.task_id IN (SELECT task_id FROM task x WHERE x.root_task_id = t.task_id)) AS approval_count,
               (SELECT count(*) FROM artifact ar
                  WHERE ar.task_id IN (SELECT task_id FROM task x WHERE x.root_task_id = t.task_id)) AS artifact_count
        FROM task t
        LEFT JOIN space s ON s.space_id = t.space_id
        WHERE {" AND ".join(clauses)}
        ORDER BY t.created_at DESC
        LIMIT %s
    """
    params.append(fetch_cap)
    rows = _safe_query_all("conclave_app", sql, tuple(params))

    return _shape_task_rows(query, space, space_id, only_with_harness, cap, rows)


def list_spaces(*, query: str = "", limit: int = 50) -> list[dict[str, Any]]:
    """List Conclave spaces that have agent runs, ordered by most recent run."""
    cap = max(1, min(int(limit), 200))
    clauses = ["1=1"]
    params: list[Any] = []
    if query:
        clauses.append("(s.space_id ILIKE %s OR s.name ILIKE %s OR s.created_by ILIKE %s)")
        params.extend([f"%{query}%", f"%{query}%", f"%{query}%"])
    sql = f"""
        SELECT s.space_id, s.name, s.kind, s.created_by, s.current_epoch, s.division_id, s.created_at,
               count(t.task_id) FILTER (WHERE t.parent_task_id IS NULL) AS root_tasks,
               count(t.task_id) AS all_tasks,
               max(t.created_at) AS last_run_at
        FROM space s
        JOIN task t ON t.space_id = s.space_id
        WHERE {" AND ".join(clauses)}
        GROUP BY s.space_id, s.name, s.kind, s.created_by, s.current_epoch, s.division_id, s.created_at
        ORDER BY last_run_at DESC NULLS LAST
        LIMIT %s
    """
    params.append(cap)
    rows = _safe_query_all("conclave_app", sql, tuple(params))
    return [
        {
            "spaceId": str(r["space_id"]),
            "name": str(r.get("name") or r["space_id"]),
            "kind": str(r.get("kind") or "personal"),
            "createdBy": str(r.get("created_by") or ""),
            "epoch": int(r.get("current_epoch") or 1),
            "divisionId": r.get("division_id"),
            "createdAt": r.get("created_at"),
            "rootTaskCount": int(r.get("root_tasks") or 0),
            "totalTaskCount": int(r.get("all_tasks") or 0),
            "lastRunAt": r.get("last_run_at"),
        }
        for r in rows
    ]
