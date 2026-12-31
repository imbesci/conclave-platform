from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from observability import harness_files, safe_paths, sandbox_files, scrubbing
from observability.plinko.texts import _clean_trunc, _extract_text
from observability.settings import HARNESS_DIR


def _validate_task_id(task_id: str) -> str:
    tid = (task_id or "").strip()
    if not sandbox_files._SANDBOX_ID_RE.fullmatch(tid) or tid in (".", ".."):
        raise ValueError(f"invalid task_id: {task_id!r}")
    return tid


def _harness_path(task_id: str) -> Path | None:
    _validate_task_id(task_id)
    if not HARNESS_DIR.exists():
        return None
    try:
        p = safe_paths.safe_resolve_under(HARNESS_DIR, f"{task_id}/main.jsonl")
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
                        prompt = _clean_trunc(scrubbing.scrub_text(_extract_text(m.get("content"))), 120)
                    elif kind == "pi.assistant":
                        turns += 1
                        usage = m.get("usage") if isinstance(m.get("usage"), dict) else {}
                        cobj = usage.get("cost") if isinstance(usage.get("cost"), dict) else {}
                        cost += harness_files._safe_float(cobj.get("total"))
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
