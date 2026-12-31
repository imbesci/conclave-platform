from __future__ import annotations

import json
from typing import Any

from observability import harness_files, scrubbing
from observability.plinko.harness_meta import _harness_path, _validate_task_id
from observability.plinko.lanes import tool_lane
from observability.plinko.lists import _label_name_map, _safe_query_all
from observability.plinko.texts import _clean_trunc, _extract_text, _extract_thinking, _short_args


def _find_task(req_id):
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
    return trow, resolved_id, harness_file, denied_lanes, approvals


def _load_artifacts_and_taints(resolved_id):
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
    return artifacts, taint_names, taints


def _read_events(
    tool_results: dict[str, dict[str, Any]],
    turns: list[dict[str, Any]],
    final_text,
    conv_roles: dict[int, str],
    conv_sub_idx,
    parsed_records: list[dict[str, Any]],
):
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
            txt = scrubbing.scrub_text(_extract_text(content).strip())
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
                    "tokens": harness_files._safe_int(usage.get("totalTokens")),
                    "inTokens": harness_files._safe_int(usage.get("input")),
                    "outTokens": harness_files._safe_int(usage.get("output")),
                    "cacheRead": harness_files._safe_int(usage.get("cacheRead")),
                    "cost": round(harness_files._safe_float(cobj.get("total")), 5),
                    "thinking": _extract_thinking(content),
                    "textPreview": _clean_trunc(txt, 180) if txt else "",
                    "calls": calls,
                }
            )
    return final_text


def _read_harness(
    harness_file,
    tool_results: dict[str, dict[str, Any]],
    turns: list[dict[str, Any]],
    prompt_text,
    final_text,
    conv_roles: dict[int, str],
    conv_sub_idx,
    conv_prompts: dict[str, str],
    terminal_sub_status: str | None,
):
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
                        txt = scrubbing.scrub_text(_extract_text(m.get("content")).strip())
                        if cid == 1 and not prompt_text and txt:
                            prompt_text = txt
                        elif cid != 1 and str(cid) not in conv_prompts and txt:
                            conv_prompts[str(cid)] = _clean_trunc(txt, 160)
                    elif kind == "pi.tool-result":
                        tcid = str(m.get("toolCallId") or "")
                        res_txt = scrubbing.scrub_text(_extract_text(m.get("content")).strip())
                        tool_results[tcid] = {
                            "isError": bool(m.get("isError")),
                            "preview": _clean_trunc(res_txt, 220),
                            "ts": m.get("timestamp") or ts_ms,
                        }

        final_text = _read_events(tool_results, turns, final_text, conv_roles, conv_sub_idx, parsed_records)
    return prompt_text, final_text, terminal_sub_status


def build_plinko_task(task_id: str) -> dict[str, Any]:
    """Assemble the complete Plinko pegboard payload for a single ``task_id``."""
    req_id = _validate_task_id(task_id)

    trow, resolved_id, harness_file, denied_lanes, approvals = _find_task(req_id)

    artifacts, taint_names, taints = _load_artifacts_and_taints(resolved_id)

    tool_results: dict[str, dict[str, Any]] = {}
    turns: list[dict[str, Any]] = []
    prompt_text = ""
    final_text = ""
    conv_roles: dict[int, str] = {1: "lead"}
    conv_sub_idx = 0
    conv_prompts: dict[str, str] = {}
    terminal_sub_status: str | None = None

    prompt_text, final_text, terminal_sub_status = _read_harness(
        harness_file,
        tool_results,
        turns,
        prompt_text,
        final_text,
        conv_roles,
        conv_sub_idx,
        conv_prompts,
        terminal_sub_status,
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
    return scrubbing.scrub_obj(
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
