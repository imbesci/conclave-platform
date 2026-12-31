from __future__ import annotations

import heapq
import json
from typing import Any

from observability.scrubbing import scrub_obj
from observability.settings import LOGS_DIR
from observability.trace_ids import normalize_trace_id


def query_logs(
    *,
    trace_id: str | None = None,
    task_id: str | None = None,
    service: str | None = None,
    level: str | None = None,
    event: str | None = None,
    limit: int = 250,
) -> list[dict[str, Any]]:
    """Query unified structured JSON logs across all services in ``.conclave/logs/*.log``.

    Streams line-by-line keeping only the latest ``limit`` matches in a bounded min-heap (O(limit) memory),
    then returns them in chronological order.
    """
    norm_tid = normalize_trace_id(trace_id) if trace_id else None
    norm_lvl = level.strip().upper() if level else None
    cap = max(1, min(int(limit), 5000))
    if not LOGS_DIR.exists():
        return []
    heap: list[tuple[str, int, dict[str, Any]]] = []
    seq = 0
    for log_file in sorted(LOGS_DIR.glob("*.log")):
        if not log_file.is_file() or log_file.is_symlink():
            continue
        file_svc = log_file.stem
        try:
            with log_file.open("r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    s = line.strip()
                    if not s.startswith("{"):
                        continue
                    try:
                        rec = json.loads(s)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(rec, dict):
                        continue
                    if norm_tid and str(rec.get("trace_id") or "").lower() != norm_tid:
                        continue
                    if task_id and task_id not in (rec.get("task_id"), rec.get("root_task_id")):
                        continue
                    rec_svc = str(rec.get("service") or file_svc)
                    if service and service not in (rec_svc, file_svc):
                        continue
                    if norm_lvl and str(rec.get("level") or "").upper() != norm_lvl:
                        continue
                    if event and str(rec.get("event") or "") != event:
                        continue
                    rec.setdefault("service", rec_svc)
                    ts_key = str(rec.get("ts") or "")
                    entry = (ts_key, seq, scrub_obj(rec))
                    seq += 1
                    if len(heap) < cap:
                        heapq.heappush(heap, entry)
                    elif entry[:2] > heap[0][:2]:
                        heapq.heapreplace(heap, entry)
        except OSError:
            continue
    heap.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in heap]
