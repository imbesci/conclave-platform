"""Strictly read-only PostgreSQL access across all Conclave databases."""

from __future__ import annotations

import datetime
import decimal
import json
import re
import uuid
from typing import Any

import psycopg
from psycopg.rows import dict_row

from .config import CONCLAVE_DATABASES, PG_BASE, scrub_obj


def _serialize(val: Any) -> Any:
    if val is None or isinstance(val, (bool, int, float, str)):
        return val
    if isinstance(val, (datetime.datetime, datetime.date, datetime.time)):
        return val.isoformat()
    if isinstance(val, decimal.Decimal):
        return float(val)
    if isinstance(val, uuid.UUID):
        return str(val)
    if isinstance(val, (bytes, bytearray, memoryview)):
        return f"<bytes:{len(val)}>"
    if isinstance(val, list):
        return [_serialize(x) for x in val]
    if isinstance(val, dict):
        return {str(k): _serialize(v) for k, v in val.items()}
    return str(val)


def _clean_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [scrub_obj({k: _serialize(v) for k, v in r.items()}) for r in rows]


def connect_ro(db_name: str, timeout_ms: int = 5000) -> psycopg.Connection:
    if db_name not in CONCLAVE_DATABASES:
        raise ValueError(f"unknown database: {db_name}")
    dsn = f"{PG_BASE}/{db_name}"
    return psycopg.connect(
        dsn,
        row_factory=dict_row,
        autocommit=True,
        options=f"-c default_transaction_read_only=on -c statement_timeout={timeout_ms}",
    )


def query_all(db_name: str, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> list[dict[str, Any]]:
    with connect_ro(db_name) as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return _clean_rows(cur.fetchall())


def query_one(db_name: str, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> dict[str, Any] | None:
    with connect_ro(db_name) as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
        if row is None:
            return None
        return scrub_obj({k: _serialize(v) for k, v in row.items()})


def query_scalar(db_name: str, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> Any:
    with connect_ro(db_name) as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
        if row is None:
            return None
        return _serialize(next(iter(row.values())))


def count_rows(db_name: str, table: str) -> int:
    """Rows in a table. Labeled stores hide their rows from this login, so for those it is Postgres's own estimate."""
    hidden = query_scalar(db_name, "SELECT relrowsecurity FROM pg_class WHERE oid = to_regclass(%s)", (table,))
    if hidden:
        estimate = "SELECT n_live_tup FROM pg_stat_user_tables WHERE relid = to_regclass(%s)"
        return query_scalar(db_name, estimate, (table,)) or 0
    return query_scalar(db_name, f'SELECT count(*) FROM public."{table}"') or 0


def get_databases_overview() -> list[dict[str, Any]]:
    """Return sizes, connection counts, and table lists for all Conclave databases."""
    size_rows = query_all(
        "conclave_app",
        """
        SELECT d.datname AS name,
               pg_database_size(d.datname) AS size_bytes,
               (SELECT count(*) FROM pg_stat_activity a WHERE a.datname = d.datname) AS active_connections
        FROM pg_database d
        WHERE d.datname = ANY(%s)
        ORDER BY d.datname
        """,
        (list(CONCLAVE_DATABASES),),
    )
    size_map = {r["name"]: r for r in size_rows}
    out = []
    for db_name in CONCLAVE_DATABASES:
        meta = size_map.get(db_name, {"name": db_name, "size_bytes": 0, "active_connections": 0})
        try:
            tables = query_all(
                db_name,
                """
                SELECT c.relname AS table_name,
                       pg_total_relation_size(c.oid) AS total_bytes,
                       pg_relation_size(c.oid) AS table_bytes,
                       pg_indexes_size(c.oid) AS index_bytes,
                       COALESCE(s.n_live_tup, 0) AS est_rows,
                       COALESCE(s.n_dead_tup, 0) AS dead_rows,
                       s.last_autovacuum
                FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                LEFT JOIN pg_stat_user_tables s ON s.relid = c.oid
                WHERE n.nspname = 'public' AND c.relkind = 'r'
                ORDER BY c.relname
                """,
            )
            out.append({**meta, "ok": True, "table_count": len(tables), "tables": tables})
        except (psycopg.Error, OSError, ValueError) as exc:
            out.append({**meta, "ok": False, "error": str(exc), "table_count": 0, "tables": []})
    return out


def get_table_schema(db_name: str, table_name: str) -> dict[str, Any]:
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", table_name):
        raise ValueError("invalid table name")
    columns = query_all(
        db_name,
        """
        SELECT column_name, data_type, is_nullable, column_default
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = %s
        ORDER BY ordinal_position
        """,
        (table_name,),
    )
    if not columns:
        raise ValueError(f"table not found: {table_name}")
    indexes = query_all(
        db_name,
        "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public' AND tablename = %s",
        (table_name,),
    )
    count = count_rows(db_name, table_name)
    return {"db": db_name, "table": table_name, "row_count": count, "columns": columns, "indexes": indexes}


def get_pg_activity() -> list[dict[str, Any]]:
    return query_all(
        "conclave_app",
        """
        SELECT pid, datname, usename, application_name, client_addr::text AS client_addr,
               state, wait_event_type, wait_event,
               EXTRACT(EPOCH FROM (now() - query_start))::float AS query_seconds,
               backend_start, state_change, LEFT(query, 400) AS query
        FROM pg_stat_activity
        WHERE datname = ANY(%s)
        ORDER BY state NULLS LAST, query_start DESC NULLS LAST
        LIMIT 80
        """,
        (list(CONCLAVE_DATABASES),),
    )


_DISALLOWED_SQL_RE = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|GRANT|REVOKE|COPY|VACUUM|REINDEX|CLUSTER|LOCK|CALL|DO)\b",
    re.IGNORECASE,
)


def run_readonly_sql(db_name: str, sql: str, max_rows: int = 250) -> dict[str, Any]:
    """Execute an arbitrary read-only diagnostic query safely inside a READ ONLY transaction."""
    cleaned = sql.strip().rstrip(";")
    if not cleaned:
        raise ValueError("SQL query is empty")
    if ";" in cleaned:
        raise ValueError("Multiple SQL statements are not allowed")
    # Strip string literals & comments before keyword sanity check (DB is ALSO read-only enforced by Postgres!)
    stripped = re.sub(r"'([^']|'')*'", "''", cleaned)
    stripped = re.sub(r"--[^\n]*", "", stripped)
    if _DISALLOWED_SQL_RE.search(stripped):
        raise ValueError("Only read-only SELECT / WITH / EXPLAIN queries are permitted")
    import time

    t0 = time.perf_counter()
    with connect_ro(db_name, timeout_ms=5000) as conn:
        conn.autocommit = False
        with conn.cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")
            cur.execute("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")
            if (cur.fetchone() or {}).get("rolsuper") is not False:
                # A superuser can read files on the host and stop other sessions, also in a read-only transaction.
                raise ValueError("Queries need the read-only database login. Start the Observatory with `make obs-up`")
            cur.execute(cleaned)
            cols = [d.name for d in (cur.description or [])]
            raw_rows = cur.fetchmany(max_rows + 1)
            truncated = len(raw_rows) > max_rows
            if truncated:
                raw_rows = raw_rows[:max_rows]
        conn.rollback()
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
    rows = _clean_rows(raw_rows)
    return {
        "db": db_name,
        "columns": cols,
        "rows": rows,
        "row_count": len(rows),
        "truncated": truncated,
        "elapsed_ms": elapsed_ms,
    }


SQL_TEMPLATES: list[dict[str, str]] = [
    {
        "id": "denied_tokens",
        "title": "Denied KMS Broker Tokens",
        "db": "conclave_app",
        "sql": (
            "SELECT created_at, task_id, tool, decision, reason, audience, jti\n"
            "FROM token_mint_log\n"
            "WHERE decision != 'allowed'\n"
            "ORDER BY created_at DESC\n"
            "LIMIT 100"
        ),
    },
    {
        "id": "failed_tasks",
        "title": "Failed & Cancelled Tasks",
        "db": "conclave_app",
        "sql": (
            "SELECT t.task_id, t.root_task_id, t.agent_role, t.requested_by, s.name AS space_name,\n"
            "       t.status, t.created_at, t.ended_at,\n"
            "       ROUND(EXTRACT(EPOCH FROM (COALESCE(t.ended_at, now()) - t.created_at))::numeric, 2) AS secs\n"
            "FROM task t\n"
            "LEFT JOIN space s ON s.space_id = t.space_id\n"
            "WHERE t.status IN ('failed', 'cancelled')\n"
            "ORDER BY t.created_at DESC\n"
            "LIMIT 100"
        ),
    },
    {
        "id": "slowest_steps",
        "title": "Slowest Agent Tool Steps",
        "db": "conclave_agents",
        "sql": (
            "SELECT step_id, root_task_id, task_id, role, tool, status, replay_safe,\n"
            "       ROUND(EXTRACT(EPOCH FROM (updated_at - created_at))::numeric, 3) AS duration_secs,\n"
            "       created_at\n"
            "FROM task_step\n"
            "ORDER BY (updated_at - created_at) DESC\n"
            "LIMIT 100"
        ),
    },
    {
        "id": "most_tainted",
        "title": "Tasks with Most IFC Label Reads",
        "db": "conclave_app",
        "sql": (
            "SELECT r.root_task_id, count(*) AS read_count, count(DISTINCT r.label_id) AS distinct_labels,\n"
            "       array_agg(DISTINCT r.server) AS servers, max(r.read_at) AS last_read\n"
            "FROM read_log r\n"
            "GROUP BY r.root_task_id\n"
            "ORDER BY read_count DESC\n"
            "LIMIT 50"
        ),
    },
    {
        "id": "audit_streams",
        "title": "WORM Audit Events by Stream & Op",
        "db": "conclave_app",
        "sql": (
            "SELECT stream, op, count(*) AS total,\n"
            "       count(*) FILTER (WHERE NOT exported) AS pending_export,\n"
            "       max(recorded_at) AS latest_at\n"
            "FROM audit_event\n"
            "GROUP BY stream, op\n"
            "ORDER BY total DESC"
        ),
    },
    {
        "id": "sandbox_sessions",
        "title": "Python Sandbox Sessions (Live & Paused)",
        "db": "conclave_sandbox",
        "sql": (
            "SELECT session_id, scope_key, space_id, epoch, state, save_state, save_seq, sandbox_id, started_by,\n"
            "       background, cells, array_length(variables, 1) AS vars, snapshot_files, snapshot_bytes,\n"
            "       unsaved_files, last_used_at\n"
            "FROM sandbox_session\n"
            "ORDER BY last_used_at DESC\n"
            "LIMIT 100"
        ),
    },
    {
        "id": "sandbox_activity",
        "title": "Recent Sandbox Executions",
        "db": "conclave_sandbox",
        "sql": (
            "SELECT e.event_id, e.at, e.session_id, e.sandbox_id, s.root_task_id, s.backend, e.tool, e.detail\n"
            "FROM sandbox_event e\n"
            "JOIN sandbox s ON s.sandbox_id = e.sandbox_id\n"
            "ORDER BY e.at DESC\n"
            "LIMIT 100"
        ),
    },
    {
        "id": "outbox_status",
        "title": "Actions Outbox Queue & Failures",
        "db": "conclave_actions",
        "sql": (
            "SELECT outbox_id, status, kind, requested_by, task_id, approval_id,\n"
            "       created_at, sent_at, error\n"
            "FROM outbox\n"
            "ORDER BY created_at DESC\n"
            "LIMIT 100"
        ),
    },
    {
        "id": "epoch_churn",
        "title": "Spaces with Most Epoch Transitions",
        "db": "conclave_app",
        "sql": (
            "SELECT s.space_id, s.kind, s.name, s.current_epoch, count(e.epoch) AS epoch_rows,\n"
            "       max(e.started_at) AS last_epoch_at\n"
            "FROM space s\n"
            "LEFT JOIN epoch e ON e.space_id = s.space_id\n"
            "GROUP BY s.space_id, s.kind, s.name, s.current_epoch\n"
            "ORDER BY s.current_epoch DESC, last_epoch_at DESC\n"
            "LIMIT 50"
        ),
    },
]


def load_label_map() -> dict[int, dict[str, Any]]:
    rows = query_all("conclave_app", "SELECT label_id, all_of, any_of, created_at FROM label ORDER BY label_id")
    out: dict[int, dict[str, Any]] = {}
    for r in rows:
        lid = int(r["label_id"])
        all_of = r.get("all_of") or []
        any_of = r.get("any_of") or []
        parts = []
        if all_of:
            parts.append("ALL(" + " & ".join(all_of) + ")")
        if any_of:
            parts.append("ANY(" + " | ".join(any_of) + ")")
        r["display"] = " + ".join(parts) if parts else "UNLABELED (public)"
        out[lid] = r
    return out


def json_dumps(obj: Any) -> str:
    return json.dumps(obj, default=_serialize)
