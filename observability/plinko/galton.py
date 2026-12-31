from __future__ import annotations

from typing import Any

from observability.plinko.harness_meta import _validate_task_id
from observability.plinko.lanes import LANES, SLOTS
from observability.plinko.lists import list_tasks
from observability.plinko.task_board import build_plinko_task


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
