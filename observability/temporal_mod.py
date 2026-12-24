"""Temporal workflow/metrics inspector, agent durable state, outbox & mailbox inspector."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import urllib.request
from typing import Any

from .config import LOGS_DIR, MAILBOX_FILE, TEMPORAL_ADDRESS, scrub_obj
from .db import query_all

METRICS_URL_RE = re.compile(r"Temporal Metrics:\s+(http://[^\s]+)")


def list_temporal_workflows(limit: int = 50, query: str = "") -> dict[str, Any]:
    cli = shutil.which("temporal")
    if not cli:
        return {"ok": False, "error": "temporal CLI not found in PATH", "workflows": []}
    cmd = [cli, "workflow", "list", "--address", TEMPORAL_ADDRESS, "--limit", str(max(1, min(limit, 200))), "-o", "json"]
    if query.strip():
        cmd.extend(["--query", query.strip()])
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=6, check=False)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "temporal workflow list timed out", "workflows": []}
    if proc.returncode != 0:
        return {"ok": False, "error": (proc.stderr or proc.stdout).strip()[:400], "workflows": []}
    raw = proc.stdout.strip()
    if not raw:
        return {"ok": True, "workflows": []}
    try:
        data = json.loads(raw)
        if not isinstance(data, list):
            data = [data]
    except json.JSONDecodeError:
        # Handle JSON-lines output from some temporal CLI versions
        data = []
        for ln in raw.splitlines():
            if ln.strip():
                try:
                    data.append(json.loads(ln))
                except json.JSONDecodeError:
                    pass
    workflows = []
    for item in data:
        exec_info = item.get("execution") or {}
        wtype = (item.get("type") or {}).get("name") or item.get("type")
        status = item.get("status")
        if isinstance(status, str) and status.startswith("WORKFLOW_EXECUTION_STATUS_"):
            status = status.replace("WORKFLOW_EXECUTION_STATUS_", "").title()
        wf_id = exec_info.get("workflowId") or item.get("workflowId") or ""
        task_id = wf_id.removeprefix("conclave-task-") if wf_id.startswith("conclave-task-") else None
        workflows.append(
            {
                "workflow_id": wf_id,
                "run_id": exec_info.get("runId") or item.get("runId") or "",
                "type": wtype,
                "status": status,
                "task_queue": item.get("taskQueue"),
                "start_time": item.get("startTime"),
                "close_time": item.get("closeTime"),
                "history_length": item.get("historyLength"),
                "task_id": task_id,
            }
        )
    return {"ok": True, "count": len(workflows), "workflows": workflows}


def show_temporal_workflow(workflow_id: str) -> dict[str, Any]:
    cli = shutil.which("temporal")
    if not cli:
        return {"ok": False, "error": "temporal CLI not found"}
    if not re.fullmatch(r"[A-Za-z0-9_.:/\-]{1,180}", workflow_id):
        raise ValueError("invalid workflow_id")
    cmd_desc = [cli, "workflow", "describe", "--address", TEMPORAL_ADDRESS, "-w", workflow_id, "-o", "json"]
    cmd_hist = [cli, "workflow", "show", "--address", TEMPORAL_ADDRESS, "-w", workflow_id, "-o", "json"]
    try:
        desc_p = subprocess.run(cmd_desc, capture_output=True, text=True, timeout=6, check=False)
        hist_p = subprocess.run(cmd_hist, capture_output=True, text=True, timeout=8, check=False)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "temporal CLI timed out"}

    desc = None
    if desc_p.returncode == 0 and desc_p.stdout.strip():
        try:
            desc = scrub_obj(json.loads(desc_p.stdout))
        except json.JSONDecodeError:
            desc = {"raw": desc_p.stdout[:4000]}

    events = []
    if hist_p.returncode == 0 and hist_p.stdout.strip():
        try:
            parsed = json.loads(hist_p.stdout)
            raw_events = parsed.get("events", parsed) if isinstance(parsed, dict) else parsed
            if isinstance(raw_events, list):
                for ev in raw_events[-200:]:
                    etype = str(ev.get("eventType") or "").replace("EVENT_TYPE_", "")
                    events.append(
                        {
                            "event_id": ev.get("eventId"),
                            "time": ev.get("eventTime"),
                            "type": etype,
                            "detail": scrub_obj(
                                {k: v for k, v in ev.items() if k not in ("eventId", "eventTime", "eventType", "version", "taskId")}
                            ),
                        }
                    )
        except json.JSONDecodeError:
            pass

    return {"ok": desc is not None or bool(events), "workflow_id": workflow_id, "describe": desc, "events": events}


def get_temporal_metrics() -> dict[str, Any]:
    """Scrape key Prometheus metrics from Temporal dev server's local metrics port."""
    log_path = LOGS_DIR / "temporal.log"
    url = None
    if log_path.is_file():
        matches = METRICS_URL_RE.findall(log_path.read_text(encoding="utf-8", errors="replace"))
        if matches:
            url = matches[-1]
    if not url:
        return {"ok": False, "url": None, "metrics": {}}
    try:
        with urllib.request.urlopen(url, timeout=2) as r:
            body = r.read().decode("utf-8", errors="replace")
    except (OSError, ValueError) as exc:
        return {"ok": False, "url": url, "error": str(exc), "metrics": {}}

    interesting = (
        "service_requests_total",
        "service_errors_total",
        "workflow_success",
        "workflow_failed",
        "workflow_canceled",
        "workflow_terminated",
        "activity_task_received",
        "poll_success",
        "poll_timeouts",
        "persistence_requests_total",
        "persistence_error_with_type",
        "go_goroutines",
        "go_memstats_alloc_bytes",
    )
    summary: dict[str, float] = {}
    for ln in body.splitlines():
        if not ln or ln.startswith("#"):
            continue
        for key in interesting:
            if ln.startswith(key):
                parts = ln.rsplit(" ", 1)
                if len(parts) == 2:
                    try:
                        val = float(parts[1])
                        summary[key] = round(summary.get(key, 0.0) + val, 2)
                    except ValueError:
                        pass
                break
    return {"ok": True, "url": url, "metrics": summary}


def get_durable_agent_state() -> dict[str, Any]:
    leases = query_all("conclave_agents", "SELECT * FROM harness_lease ORDER BY expires_at DESC LIMIT 50")
    parked = query_all("conclave_agents", "SELECT * FROM parked_call ORDER BY created_at DESC LIMIT 50")
    steers = query_all("conclave_agents", "SELECT * FROM task_steer ORDER BY created_at DESC LIMIT 50")
    recent_steps = query_all(
        "conclave_agents",
        """
        SELECT step_id, root_task_id, task_id, role, tool, label, replay_safe, status, created_at, updated_at,
               ROUND(EXTRACT(EPOCH FROM (updated_at - created_at))::numeric, 3)::float AS duration_secs
        FROM task_step
        ORDER BY updated_at DESC
        LIMIT 80
        """,
    )
    return {
        "leases": leases,
        "parked_calls": parked,
        "steers": steers,
        "recent_steps": recent_steps,
    }


def get_outbox_and_mailbox(limit: int = 80) -> dict[str, Any]:
    outbox = query_all(
        "conclave_actions",
        "SELECT * FROM outbox ORDER BY created_at DESC LIMIT %s",
        (limit,),
    )
    mailbox: list[dict[str, Any]] = []
    if MAILBOX_FILE.is_file():
        lines = MAILBOX_FILE.read_text(encoding="utf-8", errors="replace").splitlines()
        for ln in reversed(lines[-limit:]):
            if not ln.strip():
                continue
            try:
                mailbox.append(scrub_obj(json.loads(ln)))
            except json.JSONDecodeError:
                mailbox.append({"raw": ln})
    return {"outbox": outbox, "mailbox": mailbox}
