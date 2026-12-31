"""Live Agent Plinko trajectory builder for Conclave tasks.

Reads Pi Durable harness transcripts (``.conclave/harness/<task_id>/main.jsonl``) and correlates them
with read-only PostgreSQL metadata (``task``, ``space``, ``token_mint_log``, ``approval``, ``artifact``,
``read_log``, ``label``) so every task can be visualized on a fixed-geometry capability pegboard.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import psycopg

from observability import cli

LANES: list[dict[str, Any]] = [
    {
        "id": 0,
        "name": "Files & Docs",
        "short": ["Files &", "Docs"],
        "full": "Files & Docs (room_files, docs)",
    },
    {"id": 1, "name": "Warehouse", "short": ["Ware-", "house"], "full": "Warehouse SQL (store1)"},
    {"id": 2, "name": "CRM Notes", "short": ["CRM", "Notes"], "full": "CRM Client Notes (crm)"},
    {
        "id": 3,
        "name": "Memory & Find",
        "short": ["Memory", "& Find"],
        "full": "Memory, Search & Tool Discovery",
    },
    {"id": 4, "name": "Python Sandbox", "short": ["Python", "Sandbox"], "full": "Python Sandbox & Data Load"},
    {
        "id": 5,
        "name": "Office & Export",
        "short": ["Office &", "Export"],
        "full": "Office Docs, Slides & Export",
    },
    {
        "id": 6,
        "name": "Artifacts & Apps",
        "short": ["Artifacts", "& Apps"],
        "full": "Interactive Artifacts, Calcs & Diagrams",
    },
    {"id": 7, "name": "Delegate", "short": ["Dele-", "gate"], "full": "Subagent Delegation (Fork)"},
    {
        "id": 8,
        "name": "Actions & Gates",
        "short": ["Actions", "& Gates"],
        "full": "Outbound Actions & Human Gates",
    },
]

SLOTS: list[dict[str, str]] = [
    {"id": "answer", "label": "Direct Answer", "sub": "cited reply"},
    {"id": "deliverable", "label": "Deliverable", "sub": "pptx / xlsx / pdf"},
    {"id": "interactive", "label": "Interactive", "sub": "html / calc / map"},
    {"id": "approved_action", "label": "Action Gate", "sub": "human confirm"},
    {"id": "blocked", "label": "Blocked", "sub": "policy / DLP"},
    {"id": "cancelled", "label": "Cancelled", "sub": "stopped / err"},
]

_WS_RE = re.compile(r"\s+")


def tool_lane(name: str) -> int:
    """Map any Conclave MCP / harness tool or server name to one of the 9 fixed Plinko columns."""
    n = (name or "").strip().lower().replace(".", "__")
    if n.startswith(("room_files", "docs")):
        return 0
    if n.startswith("store1"):
        return 1
    if n.startswith("crm"):
        return 2
    if n.startswith(
        ("memory", "tool_search", "conclave__find_work", "conclave__needs_me", "skills", "workflow_state")
    ):
        return 3
    if n.startswith(("sandbox__office", "sandbox__export")):
        return 5
    if n.startswith("sandbox"):
        return 4
    if n.startswith(("artifacts", "scenarios", "diagrams", "pages", "widgets", "grids", "digest")):
        return 6
    if n == "delegate" or n.startswith("delegate"):
        return 7
    return 8


def _clean_trunc(text: str, limit: int) -> str:
    cleaned = re.sub(r"</?harness>", "", text or "")
    s = _WS_RE.sub(" ", cleaned.replace("**", "")).strip()
    if len(s) <= limit:
        return s
    cut = s[:limit].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return (cut if len(cut) > limit * 0.55 else s[:limit]) + "…"


def _short_args(args: Any) -> str:
    if not isinstance(args, dict):
        return _clean_trunc(cli.scrub_text(str(args or "")), 140)
    parts: list[str] = []
    for k, v in list(args.items())[:4]:
        if cli.SENSITIVE_KEY_RE.search(str(k)):
            parts.append(f"{k}=[REDACTED]")
        elif isinstance(v, str):
            val = _clean_trunc(cli.scrub_text(v), 56)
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
                return _clean_trunc(cli.scrub_text(raw.replace("`", "")), 220)
    return ""


def _validate_task_id(task_id: str) -> str:
    tid = (task_id or "").strip()
    if not cli._SANDBOX_ID_RE.fullmatch(tid) or tid in (".", ".."):
        raise ValueError(f"invalid task_id: {task_id!r}")
    return tid


def _harness_path(task_id: str) -> Path | None:
    _validate_task_id(task_id)
    if not cli.HARNESS_DIR.exists():
        return None
    try:
        p = cli.safe_resolve_under(cli.HARNESS_DIR, f"{task_id}/main.jsonl")
    except ValueError:
        return None
    return p if p.is_file() and not p.is_symlink() else None


def _quick_harness_meta(task_id: str) -> dict[str, Any]:
    """Fast summary of a task's harness file for list rows."""
    p = _harness_path(task_id)
    if p is None:
        return {
            "hasHarness": False,
            "harnessBytes": 0,
            "prompt": "",
            "turns": 0,
            "calls": 0,
            "errors": 0,
            "cost": 0.0,
        }
    prompt = ""
    turns = calls = errors = 0
    cost = 0.0
    try:
        size = p.stat().st_size
        with p.open("r", encoding="utf-8", errors="replace") as f:
            for line in f:
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(rec, dict):
                    continue
                for w in rec.get("writes") or []:
                    if not isinstance(w, dict) or w.get("type") != "entry":
                        continue
                    val = w.get("value")
                    if not isinstance(val, dict):
                        continue
                    kind = val.get("kind")
                    cid = val.get("conversationId", 1)
                    mlist = val.get("model")
                    m = mlist[0] if isinstance(mlist, list) and mlist and isinstance(mlist[0], dict) else None
                    if not m:
                        continue
                    if kind == "pi.user" and cid == 1 and not prompt:
                        prompt = _clean_trunc(cli.scrub_text(_extract_text(m.get("content"))), 120)
                    elif kind == "pi.assistant":
                        turns += 1
                        usage = m.get("usage") if isinstance(m.get("usage"), dict) else {}
                        cobj = usage.get("cost") if isinstance(usage.get("cost"), dict) else {}
                        cost += cli._safe_float(cobj.get("total"))
                        for item in m.get("content") or []:
                            if isinstance(item, dict) and item.get("type") == "toolCall":
                                calls += 1
                    elif kind == "pi.tool-result" and m.get("isError"):
                        errors += 1
    except OSError:
        return {
            "hasHarness": False,
            "harnessBytes": 0,
            "prompt": "",
            "turns": 0,
            "calls": 0,
            "errors": 0,
            "cost": 0.0,
        }
    return {
        "hasHarness": True,
        "harnessBytes": size,
        "prompt": prompt,
        "turns": turns,
        "calls": calls,
        "errors": errors,
        "cost": round(cost, 4),
    }


def _safe_query_all(db: str, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    try:
        return cli.query_all(db, sql, params)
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

    if not items and not rows and not space_id and not space and cli.HARNESS_DIR.exists():
        dirs = sorted(
            (d for d in cli.HARNESS_DIR.iterdir() if d.is_dir() and (d / "main.jsonl").is_file()),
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


def get_space_runs(
    space_id: str,
    *,
    status: str = "",
    query: str = "",
    limit: int = 200,
) -> dict[str, Any]:
    """Return space metadata and all agent run tasks inside ``space_id`` (e.g. ``ps_xxx``, ``sp_xxx``)."""
    sid = _validate_task_id(space_id)
    space_rows = _safe_query_all(
        "conclave_app",
        """
        SELECT space_id, name, kind, created_by, current_epoch, division_id, created_at
        FROM space
        WHERE space_id = %s
        """,
        (sid,),
    )
    tasks = list_tasks(
        limit=limit,
        query=query,
        status=status,
        space_id=sid,
        only_with_harness=False,
    )
    if not space_rows and not tasks:
        raise FileNotFoundError(f"space not found: {sid}")

    child_rows = _safe_query_all(
        "conclave_app",
        """
        SELECT task_id, root_task_id, parent_task_id, agent_role, status,
               EXTRACT(EPOCH FROM (COALESCE(ended_at, now()) - created_at))::float AS duration_sec
        FROM task
        WHERE space_id = %s AND parent_task_id IS NOT NULL
        ORDER BY created_at ASC
        """,
        (sid,),
    )
    children_by_root: dict[str, list[dict[str, Any]]] = {}
    for c in child_rows:
        rid = str(c.get("root_task_id") or c.get("parent_task_id") or "")
        dur = c.get("duration_sec")
        children_by_root.setdefault(rid, []).append(
            {
                "taskId": str(c["task_id"]),
                "agentRole": str(c.get("agent_role") or "subagent"),
                "status": str(c.get("status") or "unknown"),
                "durationSec": round(float(dur), 1) if isinstance(dur, (int, float)) else None,
            }
        )
    for t in tasks:
        t["children"] = children_by_root.get(t["taskId"], [])

    srow = space_rows[0] if space_rows else {}
    status_counts: dict[str, int] = {}
    for t in tasks:
        st = t["status"]
        status_counts[st] = status_counts.get(st, 0) + 1

    space_info = {
        "spaceId": sid,
        "name": str(srow.get("name") or (tasks[0]["spaceName"] if tasks else sid)),
        "kind": str(srow.get("kind") or (tasks[0]["spaceKind"] if tasks else "personal")),
        "createdBy": str(srow.get("created_by") or ""),
        "epoch": int(srow.get("current_epoch") or 1),
        "divisionId": srow.get("division_id"),
        "createdAt": srow.get("created_at"),
        "rootTaskCount": len(tasks),
        "subagentCount": sum(len(t["children"]) for t in tasks),
        "harnessTaskCount": sum(1 for t in tasks if t.get("hasHarness")),
        "totalCalls": sum(int(t.get("calls") or 0) for t in tasks),
        "totalErrors": sum(int(t.get("errors") or 0) for t in tasks),
        "totalCost": round(sum(float(t.get("cost") or 0.0) for t in tasks), 4),
        "statusCounts": status_counts,
    }
    return {"space": space_info, "tasks": tasks}


def build_plinko_task(task_id: str) -> dict[str, Any]:
    """Assemble the complete Plinko pegboard payload for a single ``task_id``."""
    req_id = _validate_task_id(task_id)

    trow = None
    rows = _safe_query_all(
        "conclave_app",
        """
        SELECT t.task_id, t.root_task_id, t.parent_task_id, t.space_id,
               COALESCE(s.name, 'Personal') AS space_name,
               COALESCE(s.kind, 'personal') AS space_kind,
               t.agent_role, t.purpose, t.status, t.requested_by, t.trace_id,
               t.created_at, t.ended_at,
               EXTRACT(EPOCH FROM (COALESCE(t.ended_at, now()) - t.created_at))::float AS duration_sec
        FROM task t
        LEFT JOIN space s ON s.space_id = t.space_id
        WHERE t.task_id = %s
        """,
        (req_id,),
    )
    resolved_id = req_id
    if rows:
        trow = rows[0]
        root_id = str(trow.get("root_task_id") or req_id)
        if root_id != req_id and _harness_path(req_id) is None and _harness_path(root_id) is not None:
            resolved_id = root_id
            root_rows = _safe_query_all(
                "conclave_app",
                """
                SELECT t.task_id, t.root_task_id, t.parent_task_id, t.space_id,
                       COALESCE(s.name, 'Personal') AS space_name,
                       COALESCE(s.kind, 'personal') AS space_kind,
                       t.agent_role, t.purpose, t.status, t.requested_by, t.trace_id,
                       t.created_at, t.ended_at,
                       EXTRACT(EPOCH FROM (COALESCE(t.ended_at, now()) - t.created_at))::float AS duration_sec
                FROM task t
                LEFT JOIN space s ON s.space_id = t.space_id
                WHERE t.task_id = %s
                """,
                (root_id,),
            )
            if root_rows:
                trow = root_rows[0]

    harness_file = _harness_path(resolved_id)
    if trow is None and harness_file is None:
        raise FileNotFoundError(f"task not found: {req_id}")

    trow = trow or {}
    mints = _safe_query_all(
        "conclave_app",
        """
        SELECT DISTINCT tool, decision, reason
        FROM token_mint_log
        WHERE task_id IN (SELECT task_id FROM task WHERE root_task_id = %s OR task_id = %s)
        """,
        (resolved_id, resolved_id),
    )
    denied_lanes: dict[str, list[dict[str, str]]] = {}
    for m in mints:
        if str(m.get("decision") or "").lower() != "allowed":
            lane = str(tool_lane(str(m.get("tool") or "")))
            denied_lanes.setdefault(lane, []).append(
                {"tool": str(m.get("tool") or ""), "reason": str(m.get("reason") or "denied by policy")}
            )

    approvals = _safe_query_all(
        "conclave_app",
        """
        SELECT approval_id, tool, status, approver, created_at, decided_at
        FROM approval
        WHERE task_id IN (SELECT task_id FROM task WHERE root_task_id = %s OR task_id = %s)
        ORDER BY created_at ASC
        """,
        (resolved_id, resolved_id),
    )

    artifacts = _safe_query_all(
        "conclave_app",
        """
        SELECT artifact_id, kind, COALESCE(title, name) AS title, render_mode, created_at
        FROM artifact
        WHERE task_id IN (SELECT task_id FROM task WHERE root_task_id = %s OR task_id = %s)
        ORDER BY created_at ASC
        """,
        (resolved_id, resolved_id),
    )

    lmap = _label_name_map()
    raw_reads = _safe_query_all(
        "conclave_app",
        """
        SELECT DISTINCT label_id, server
        FROM read_log
        WHERE root_task_id = %s OR task_id = %s
        ORDER BY label_id ASC
        """,
        (resolved_id, resolved_id),
    )
    taint_names: list[str] = []
    taints: list[dict[str, Any]] = []
    for r in raw_reads:
        lid = r.get("label_id")
        lname = lmap.get(int(lid), f"label:{lid}") if lid is not None else "unlabeled"
        taints.append(
            {
                "label": lid,
                "labelName": lname,
                "server": r.get("server"),
                "lane": tool_lane(str(r.get("server") or "")),
            }
        )
        if lname != "room-unlabeled" and lname not in taint_names:
            taint_names.append(lname)
    if not taint_names:
        taint_names = ["unlabeled"]

    tool_results: dict[str, dict[str, Any]] = {}
    turns: list[dict[str, Any]] = []
    prompt_text = ""
    final_text = ""
    conv_roles: dict[int, str] = {1: "lead"}
    conv_sub_idx = 0
    conv_prompts: dict[str, str] = {}
    terminal_sub_status: str | None = None

    if harness_file is not None:
        raw_lines = harness_file.read_text(encoding="utf-8", errors="replace").splitlines()
        parsed_records: list[dict[str, Any]] = []
        for line in raw_lines:
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(rec, dict):
                parsed_records.append(rec)

        for rec in parsed_records:
            ts_ms = rec.get("ts")
            for w in rec.get("writes") or []:
                if not isinstance(w, dict):
                    continue
                wt = w.get("type")
                val = w.get("value")
                if not isinstance(val, dict):
                    continue
                if wt == "submission" and val.get("conversationId") == 1 and val.get("status"):
                    terminal_sub_status = str(val["status"])
                elif wt == "entry":
                    cid = int(val.get("conversationId") or 1)
                    kind = val.get("kind")
                    mlist = val.get("model")
                    m = mlist[0] if isinstance(mlist, list) and mlist and isinstance(mlist[0], dict) else None
                    if not m:
                        continue
                    if kind == "pi.user":
                        txt = cli.scrub_text(_extract_text(m.get("content")).strip())
                        if cid == 1 and not prompt_text and txt:
                            prompt_text = txt
                        elif cid != 1 and str(cid) not in conv_prompts and txt:
                            conv_prompts[str(cid)] = _clean_trunc(txt, 160)
                    elif kind == "pi.tool-result":
                        tcid = str(m.get("toolCallId") or "")
                        res_txt = cli.scrub_text(_extract_text(m.get("content")).strip())
                        tool_results[tcid] = {
                            "isError": bool(m.get("isError")),
                            "preview": _clean_trunc(res_txt, 220),
                            "ts": m.get("timestamp") or ts_ms,
                        }

        seq = 0
        for rec in parsed_records:
            for w in rec.get("writes") or []:
                if not isinstance(w, dict) or w.get("type") != "entry":
                    continue
                val = w.get("value")
                if not isinstance(val, dict) or val.get("kind") != "pi.assistant":
                    continue
                cid = int(val.get("conversationId") or 1)
                if cid not in conv_roles:
                    conv_sub_idx += 1
                    conv_roles[cid] = f"subagent-{conv_sub_idx}"
                mlist = val.get("model")
                m = mlist[0] if isinstance(mlist, list) and mlist and isinstance(mlist[0], dict) else None
                if not m:
                    continue
                content = m.get("content") or []
                usage = m.get("usage") if isinstance(m.get("usage"), dict) else {}
                cobj = usage.get("cost") if isinstance(usage.get("cost"), dict) else {}
                calls: list[dict[str, Any]] = []
                for c in content if isinstance(content, list) else []:
                    if isinstance(c, dict) and c.get("type") == "toolCall":
                        tcid = str(c.get("id") or "")
                        tr = tool_results.get(tcid, {})
                        cname = str(c.get("name") or "unknown")
                        calls.append(
                            {
                                "id": tcid,
                                "name": cname,
                                "lane": tool_lane(cname),
                                "args": _short_args(c.get("arguments") or {}),
                                "isError": bool(tr.get("isError", False)),
                                "resultPreview": str(tr.get("preview") or ""),
                            }
                        )
                txt = cli.scrub_text(_extract_text(content).strip())
                if cid == 1 and txt and not calls:
                    final_text = _clean_trunc(txt, 240)
                seq += 1
                turns.append(
                    {
                        "seq": seq,
                        "convId": cid,
                        "role": conv_roles[cid],
                        "model": str(m.get("model") or ""),
                        "ts": m.get("timestamp"),
                        "tokens": cli._safe_int(usage.get("totalTokens")),
                        "inTokens": cli._safe_int(usage.get("input")),
                        "outTokens": cli._safe_int(usage.get("output")),
                        "cacheRead": cli._safe_int(usage.get("cacheRead")),
                        "cost": round(cli._safe_float(cobj.get("total")), 5),
                        "thinking": _extract_thinking(content),
                        "textPreview": _clean_trunc(txt, 180) if txt else "",
                        "calls": calls,
                    }
                )

    status = str(trow.get("status") or terminal_sub_status or "done")
    all_tool_names = {c["name"] for tr in turns for c in tr["calls"]}
    if status in ("cancelled", "failed", "error"):
        outcome_slot = "cancelled"
    elif status in ("blocked", "denied"):
        outcome_slot = "blocked"
    elif any(n.startswith(("artifacts__", "pages__", "scenarios__", "diagrams__")) for n in all_tool_names):
        outcome_slot = "interactive"
    elif (
        any(n.startswith(("sandbox__office_create", "sandbox__export")) for n in all_tool_names) or artifacts
    ):
        outcome_slot = "deliverable"
    elif approvals:
        outcome_slot = "approved_action"
    else:
        outcome_slot = "answer"

    dur = trow.get("duration_sec")
    return cli.scrub_obj(
        {
            "taskId": resolved_id,
            "requestedTaskId": req_id,
            "spaceId": trow.get("space_id"),
            "spaceName": str(trow.get("space_name") or "Personal"),
            "spaceKind": str(trow.get("space_kind") or "personal"),
            "agentRole": str(trow.get("agent_role") or "lead"),
            "purpose": str(trow.get("purpose") or "chat"),
            "requestedBy": str(trow.get("requested_by") or ""),
            "traceId": trow.get("trace_id"),
            "status": status,
            "createdAt": trow.get("created_at"),
            "endedAt": trow.get("ended_at"),
            "durationSec": round(float(dur), 1) if isinstance(dur, (int, float)) else None,
            "prompt": _clean_trunc(prompt_text, 240),
            "finalPreview": final_text,
            "outcomeSlot": outcome_slot,
            "hasHarness": harness_file is not None,
            "convRoles": {str(k): v for k, v in conv_roles.items()},
            "convPrompts": conv_prompts,
            "deniedLanes": denied_lanes,
            "approvals": approvals,
            "artifacts": artifacts,
            "taints": taints,
            "taintNames": taint_names,
            "totalTokens": sum(tr["tokens"] for tr in turns),
            "totalCost": round(sum(tr["cost"] for tr in turns), 4),
            "totalCalls": sum(len(tr["calls"]) for tr in turns),
            "totalErrors": sum(1 for tr in turns for c in tr["calls"] if c["isError"]),
            "turns": turns,
        }
    )


def build_galton_aggregate(
    task_ids: list[str] | None = None, *, limit: int = 12, space: str = "", space_id: str = ""
) -> dict[str, Any]:
    """Aggregate multiple Conclave tasks onto a 5-phase × 9-lane Galton density board."""
    ids = [_validate_task_id(tid) for tid in (task_ids or []) if tid.strip()]
    if not ids:
        recent = list_tasks(
            limit=max(2, min(int(limit), 30)),
            space=space,
            space_id=space_id,
            only_with_harness=True,
        )
        ids = [t["taskId"] for t in recent]

    tasks: list[dict[str, Any]] = []
    for tid in ids[:30]:
        try:
            tasks.append(build_plinko_task(tid))
        except (FileNotFoundError, ValueError):
            continue

    bands = [
        "Phase 1 · Orient",
        "Phase 2 · Gather",
        "Phase 3 · Deepen",
        "Phase 4 · Compute",
        "Phase 5 · Produce",
    ]
    cells: list[list[dict[str, Any]]] = [
        [{"calls": 0, "errors": 0, "tasks": [], "tools": {}} for _ in range(len(LANES))]
        for _ in range(len(bands))
    ]
    transitions: dict[str, int] = {}
    slot_counts: dict[str, list[dict[str, Any]]] = {s["id"]: [] for s in SLOTS}

    for task in tasks:
        slot = task["outcomeSlot"] if task["outcomeSlot"] in slot_counts else "answer"
        slot_counts[slot].append(
            {
                "taskId": task["taskId"],
                "status": task["status"],
                "spaceName": task["spaceName"],
                "prompt": task["prompt"][:80],
            }
        )
        active_turns = [tr for tr in task["turns"] if tr["calls"]]
        n = max(1, len(active_turns))
        prev_band = -1
        prev_lanes: set[int] = set()

        for idx, tr in enumerate(active_turns):
            band = min(len(bands) - 1, int((idx / n) * len(bands)))
            lanes_here: set[int] = set()
            for c in tr["calls"]:
                lane = int(c["lane"])
                cell = cells[band][lane]
                cell["calls"] += 1
                if c["isError"]:
                    cell["errors"] += 1
                if task["taskId"] not in cell["tasks"]:
                    cell["tasks"].append(task["taskId"])
                tname = str(c["name"])
                cell["tools"][tname] = int(cell["tools"].get(tname, 0)) + 1
                lanes_here.add(lane)

            if prev_band != -1 and band > prev_band:
                for l1 in prev_lanes:
                    for l2 in lanes_here:
                        k = f"{prev_band},{l1}->{band},{l2}"
                        transitions[k] = transitions.get(k, 0) + 1
            if band != prev_band:
                prev_band = band
                prev_lanes = set(lanes_here)
            else:
                prev_lanes |= lanes_here

    return {
        "taskCount": len(tasks),
        "taskIds": [t["taskId"] for t in tasks],
        "totalTurns": sum(len(t["turns"]) for t in tasks),
        "totalCalls": sum(t["totalCalls"] for t in tasks),
        "totalErrors": sum(t["totalErrors"] for t in tasks),
        "totalTokens": sum(t["totalTokens"] for t in tasks),
        "totalCost": round(sum(t["totalCost"] for t in tasks), 4),
        "bands": bands,
        "cells": cells,
        "transitions": transitions,
        "slots": slot_counts,
    }
