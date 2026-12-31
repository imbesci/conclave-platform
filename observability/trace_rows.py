from __future__ import annotations

from typing import Any

import psycopg

from observability.databases import query_all
from observability.scrubbing import scrub_text


def _safe_db_query(
    db_name: str, sql: str, params: tuple[Any, ...], errors: dict[str, str] | None = None, key: str = ""
) -> list[dict[str, Any]]:
    try:
        return query_all(db_name, sql, params)
    except (psycopg.Error, ValueError, OSError) as exc:
        if errors is not None:
            errors[key or db_name] = f"{type(exc).__name__}: {scrub_text(str(exc))[:200]}"
        return []


def query_db_by_trace_id(
    trace_id: str, *, errors: dict[str, str] | None = None
) -> dict[str, list[dict[str, Any]]]:
    """Query correlated Postgres rows across Conclave databases for one W3C ``trace_id``."""
    queries: list[tuple[str, str, str]] = [
        (
            "tasks",
            "conclave_app",
            (
                "SELECT task_id, root_task_id, parent_task_id, space_id, epoch, agent_role, purpose, status, "
                "requested_by, created_at, ended_at, trace_id FROM task WHERE trace_id = %s ORDER BY created_at ASC LIMIT 100"
            ),
        ),
        (
            "launches",
            "conclave_app",
            (
                "SELECT launch_id, task_id, space_id, role, purpose, purpose_ref, status, attempts, error, created_at, trace_id "
                "FROM agent_launch WHERE trace_id = %s ORDER BY created_at ASC LIMIT 100"
            ),
        ),
        (
            "approvals",
            "conclave_app",
            (
                "SELECT approval_id, task_id, tool, status, approver, created_at, decided_at, trace_id "
                "FROM approval WHERE trace_id = %s ORDER BY created_at ASC LIMIT 100"
            ),
        ),
        (
            "token_mints",
            "conclave_app",
            (
                "SELECT jti, task_id, audience, tool, decision, reason, created_at, trace_id "
                "FROM token_mint_log WHERE trace_id = %s ORDER BY created_at ASC LIMIT 200"
            ),
        ),
        (
            "sandbox_audit",
            "conclave_app",
            (
                "SELECT event_id, space_id, task_id, root_task_id, session_id, sandbox_id, event_kind, occurred_at, trace_id "
                "FROM sandbox_audit_event WHERE trace_id = %s ORDER BY occurred_at ASC LIMIT 200"
            ),
        ),
        (
            "domain_events",
            "conclave_app",
            (
                "SELECT event_id, kind, space_id, actor, ref_id, bus_event_id, causation_id, created_at, trace_id "
                "FROM domain_event WHERE trace_id = %s ORDER BY created_at ASC LIMIT 200"
            ),
        ),
        (
            "audit_events",
            "conclave_app",
            (
                "SELECT seq, stream, record_id, op, txid::text AS txid, recorded_at, trace_id "
                "FROM audit_event WHERE trace_id = %s ORDER BY seq ASC LIMIT 200"
            ),
        ),
        (
            "outbox",
            "conclave_actions",
            (
                "SELECT outbox_id, approval_id, task_id, space_id, kind, status, attempts, error, created_at, sent_at, trace_id "
                "FROM outbox WHERE trace_id = %s ORDER BY created_at ASC LIMIT 100"
            ),
        ),
    ]
    out: dict[str, list[dict[str, Any]]] = {}
    for key, db_name, sql in queries:
        rows = _safe_db_query(db_name, sql, (trace_id,), errors=errors, key=key)
        if rows:
            out[key] = rows
    return out
