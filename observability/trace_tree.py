from __future__ import annotations

from typing import Any


def render_trace_tree(report: dict[str, Any]) -> str:
    """Format an ``investigate_trace`` report as a crisp, human- and AI-readable causal timeline."""
    s = report["summary"]
    lines = [
        f"Trace:    {report['trace_id']}  (X-Ray: {report.get('xray_trace_id', '')})",
        f"Services: {', '.join(s['services']) or '(none)'}",
        f"Counts:   spans={s['span_count']} logs={s['log_count']} errors={s['error_count']} db={s['db_counts']}",
    ]
    if s["task_ids"]:
        lines.append(f"Tasks:    {', '.join(s['task_ids'])}")
    lines.append("")
    lines.append("Timeline:")
    for item in report["timeline"]:
        ts = str(item.get("ts") or "")
        t_short = ts[11:23] if len(ts) >= 23 else ts
        src = item["source"]
        if src == "span":
            dur = f"{item.get('duration_ms', 0)}ms"
            err = f" ERROR={item['error']}" if item.get("error") else ""
            lines.append(
                f"  {t_short} [SPAN] {item['service']:<22} {item['name']} ({dur}) [{item['status']}]{err}"
            )
        elif src == "log":
            ev = f" {item['event']}" if item.get("event") else ""
            err = (
                f" ERR={item['error'].get('type')}:{item['error'].get('message')}"
                if isinstance(item.get("error"), dict)
                else ""
            )
            lines.append(f"  {t_short} [{item['level'][:3]:<4}] {item['service']:<22}{ev} {item['msg']}{err}")
        else:
            rec = item.get("record") or {}
            brief = " ".join(
                f"{k}={v}"
                for k, v in rec.items()
                if k
                in (
                    "stream",
                    "record_id",
                    "op",
                    "task_id",
                    "launch_id",
                    "approval_id",
                    "tool",
                    "decision",
                    "status",
                    "event_kind",
                    "outbox_id",
                )
                and v is not None
            )
            lines.append(f"  {t_short} [{src:<16}] {brief}")
    if report.get("harness"):
        lines.append("")
        lines.append("Harness:")
        for tid, h in report["harness"].items():
            lines.append(
                f"  {tid}: status={h['terminal_status']} turns={h['turns']} tools={h['tool_calls']} "
                f"errors={h['tool_errors']} tokens={h['total_tokens']} cost=${h['total_cost']}"
            )
    return "\n".join(lines)
