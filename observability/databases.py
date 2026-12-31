from __future__ import annotations

import datetime
import decimal
import math
import re
import time
import uuid
from typing import Any

import psycopg
from psycopg.rows import dict_row

from observability.scrubbing import scrub_obj
from observability.settings import CONCLAVE_DATABASES, PG_BASE

_DISALLOWED_SQL_RE = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|GRANT|REVOKE|COPY|VACUUM|REINDEX|CLUSTER|LOCK|CALL|DO)\b",
    re.IGNORECASE,
)


def _serialize(val: Any) -> Any:
    if val is None or isinstance(val, (bool, int, str)):
        return val
    if isinstance(val, float):
        return val if math.isfinite(val) else str(val)
    if isinstance(val, (datetime.datetime, datetime.date, datetime.time)):
        return val.isoformat()
    if isinstance(val, decimal.Decimal):
        f = float(val)
        return f if math.isfinite(f) else str(val)
    if isinstance(val, uuid.UUID):
        return str(val)
    if isinstance(val, (bytes, bytearray, memoryview)):
        return f"<bytes:{len(val)}>"
    if isinstance(val, list):
        return [_serialize(x) for x in val]
    if isinstance(val, dict):
        return {str(k): _serialize(v) for k, v in val.items()}
    return str(val)


def connect_ro(db_name: str, timeout_ms: int = 5000) -> psycopg.Connection:
    if db_name not in CONCLAVE_DATABASES:
        raise ValueError(f"unknown database: {db_name}")
    return psycopg.connect(
        f"{PG_BASE}/{db_name}",
        row_factory=dict_row,
        autocommit=True,
        options=f"-c default_transaction_read_only=on -c statement_timeout={timeout_ms}",
    )


def query_all(db_name: str, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> list[dict[str, Any]]:
    with connect_ro(db_name) as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return [scrub_obj({k: _serialize(v) for k, v in r.items()}) for r in cur.fetchall()]


def query_one(db_name: str, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> dict[str, Any] | None:
    rows = query_all(db_name, sql, params)
    return rows[0] if rows else None


def count_rows(db_name: str, table: str) -> int:
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", table):
        raise ValueError("invalid table name")
    row = query_one(db_name, "SELECT relrowsecurity FROM pg_class WHERE oid = to_regclass(%s)", (table,))
    if row and row["relrowsecurity"]:
        est = query_one(
            db_name, "SELECT n_live_tup FROM pg_stat_user_tables WHERE relid = to_regclass(%s)", (table,)
        )
        return int((est or {}).get("n_live_tup") or 0)
    cnt = query_one(db_name, f'SELECT count(*) AS n FROM public."{table}"')
    return int((cnt or {}).get("n") or 0)


def run_readonly_sql(db_name: str, sql: str, max_rows: int = 250) -> dict[str, Any]:
    """Execute a single read-only diagnostic query using a non-superuser login."""
    cleaned = sql.strip().rstrip(";")
    if not cleaned:
        raise ValueError("SQL query is empty")
    if ";" in cleaned:
        raise ValueError("Multiple SQL statements are not allowed")
    stripped = re.sub(r"--[^\n]*", "", re.sub(r"'([^']|'')*'", "''", cleaned))
    if _DISALLOWED_SQL_RE.search(stripped):
        raise ValueError("Only read-only SELECT / WITH / EXPLAIN queries are permitted")
    limit = max(1, min(int(max_rows), 5000))
    t0 = time.perf_counter()
    with connect_ro(db_name, timeout_ms=5000) as conn:
        conn.autocommit = False
        with conn.cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")
            cur.execute("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")
            if (cur.fetchone() or {}).get("rolsuper") is not False:
                raise ValueError(
                    "Queries need a non-superuser read-only login (run `python3 local/stack.py observer` or set CONCLAVE_OBS_PG)"
                )
            cur.execute(cleaned)
            cols = [d.name for d in (cur.description or [])]
            raw_rows = cur.fetchmany(limit + 1)
        conn.rollback()
    truncated = len(raw_rows) > limit
    rows = [scrub_obj({k: _serialize(v) for k, v in r.items()}) for r in raw_rows[:limit]]
    return {
        "db": db_name,
        "columns": cols,
        "rows": rows,
        "row_count": len(rows),
        "truncated": truncated,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000, 2),
    }
