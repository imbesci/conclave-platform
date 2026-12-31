"""Live Agent Plinko trajectory builder for Conclave tasks.

Reads Pi Durable harness transcripts (``.conclave/harness/<task_id>/main.jsonl``) and correlates them
with read-only PostgreSQL metadata (``task``, ``space``, ``token_mint_log``, ``approval``, ``artifact``,
``read_log``, ``label``) so every task can be visualized on a fixed-geometry capability pegboard.
"""

from __future__ import annotations

from typing import Any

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
