from __future__ import annotations

import json
import math
from typing import Any

from observability.safe_paths import safe_resolve_under
from observability.sandbox_files import _SANDBOX_ID_RE
from observability.settings import HARNESS_DIR


def _safe_int(val: Any) -> int:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return 0
    return int(val) if math.isfinite(val) else 0


def _safe_float(val: Any) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return 0.0
    return float(val) if math.isfinite(val) else 0.0


def summarize_harness(task_id: str) -> dict[str, Any]:
    if not _SANDBOX_ID_RE.fullmatch(task_id) or task_id in (".", ".."):
        raise ValueError(f"invalid task_id: {task_id}")
    path = safe_resolve_under(HARNESS_DIR, f"{task_id}/main.jsonl")
    if not path.is_file():
        raise FileNotFoundError(f"harness transcript not found for task: {task_id}")
    turns = tool_calls = tool_errors = in_tok = out_tok = cache_r = cache_w = tot_tok = 0
    cost = 0.0
    models: dict[str, int] = {}
    status: str | None = None
    with path.open("r", encoding="utf-8", errors="replace") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(rec, dict):
                continue
            writes = rec.get("writes")
            if not isinstance(writes, list):
                continue
            for w in writes:
                if not isinstance(w, dict):
                    continue
                val = w.get("value")
                if not isinstance(val, dict):
                    continue
                if w.get("type") == "submission" and val.get("conversationId") == 1 and val.get("status"):
                    status = str(val["status"])
                elif w.get("type") == "entry":
                    kind = val.get("kind")
                    model_list = val.get("model")
                    m = (
                        model_list[0]
                        if isinstance(model_list, list) and model_list and isinstance(model_list[0], dict)
                        else None
                    )
                    if not m:
                        continue
                    if kind == "pi.assistant":
                        turns += 1
                        mid = str(m.get("model") or "unknown")
                        models[mid] = models.get(mid, 0) + 1
                        u = m.get("usage") if isinstance(m.get("usage"), dict) else {}
                        in_tok += _safe_int(u.get("input"))
                        out_tok += _safe_int(u.get("output"))
                        cache_r += _safe_int(u.get("cacheRead"))
                        cache_w += _safe_int(u.get("cacheWrite"))
                        tot_tok += _safe_int(u.get("totalTokens"))
                        c = u.get("cost") if isinstance(u.get("cost"), dict) else {}
                        cost += _safe_float(c.get("total"))
                    elif kind == "pi.tool-result":
                        tool_calls += 1
                        tool_errors += int(bool(m.get("isError")))
    return {
        "task_id": task_id,
        "turns": turns,
        "tool_calls": tool_calls,
        "tool_errors": tool_errors,
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "cache_read": cache_r,
        "cache_write": cache_w,
        "total_tokens": tot_tok,
        "total_cost": round(cost, 6),
        "models": models,
        "terminal_status": status,
    }


def harness_stats() -> dict[str, Any]:
    tasks = []
    if HARNESS_DIR.exists():
        for d in sorted(HARNESS_DIR.iterdir()):
            if d.is_dir() and _SANDBOX_ID_RE.fullmatch(d.name) and (d / "main.jsonl").is_file():
                tasks.append(summarize_harness(d.name))
    totals = {
        k: sum(t[k] for t in tasks)
        for k in (
            "turns",
            "tool_calls",
            "tool_errors",
            "input_tokens",
            "output_tokens",
            "cache_read",
            "cache_write",
            "total_tokens",
        )
    }
    totals["harness_tasks"] = len(tasks)
    totals["total_cost"] = round(sum(t["total_cost"] for t in tasks), 6)
    denom = totals["input_tokens"] + totals["cache_read"] + totals["cache_write"]
    totals["cache_hit_pct"] = round(totals["cache_read"] / denom * 100, 1) if denom else 0.0
    return {"totals": totals, "tasks": sorted(tasks, key=lambda x: x["total_cost"], reverse=True)[:25]}
