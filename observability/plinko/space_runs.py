from __future__ import annotations

from typing import Any

from observability.plinko.harness_meta import _validate_task_id
from observability.plinko.lists import _safe_query_all, list_tasks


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
