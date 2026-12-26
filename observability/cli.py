"""Conclave local diagnostic CLI: WORM audit verifier, Pi harness JSONL analytics, sandbox & read-only SQL inspector.

Local traces are handled by ``grafana/otel-lgtm`` (``make obs-up``) and Temporal UI (``:8233``).
"""

from __future__ import annotations

import argparse
import datetime
import decimal
import hashlib
import json
import math
import os
import re
import sys
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import psycopg
from psycopg.rows import dict_row

PLATFORM_DIR = Path(__file__).resolve().parents[1]
STATE_DIR = Path(os.environ.get("CONCLAVE_STATE_DIR", str(PLATFORM_DIR / ".conclave"))).resolve()
AUDIT_DIR = STATE_DIR / "audit"
HARNESS_DIR = STATE_DIR / "harness"
SANDBOX_DIR = STATE_DIR / "sandboxes"


def _default_observer_pg() -> str:
    if os.environ.get("CONCLAVE_OBS_PG"):
        return os.environ["CONCLAVE_OBS_PG"].rstrip("/")
    base = os.environ.get("CONCLAVE_PG", "postgresql://postgres@localhost:5432").rstrip("/")
    scheme, _, rest = base.partition("://")
    return f"{scheme}://conclave_observer@{rest.rpartition('@')[2]}"


PG_BASE = _default_observer_pg()

CONCLAVE_DATABASES = (
    "conclave_app",
    "conclave_agents",
    "conclave_sandbox",
    "conclave_store1",
    "conclave_docs",
    "conclave_actions",
)

GENESIS_HASH = "sha256:" + ("0" * 64)
_SANDBOX_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
SENSITIVE_KEY_RE = re.compile(
    r"(ciphertext|nonce|signing_secret|api_key|secret_key|control_key|password|private_key|broker_key|codec_key)",
    re.IGNORECASE,
)
SECRET_VALUE_RE = re.compile(
    r"(Bearer\s+[A-Za-z0-9._\-]{16,}|sk-or-v1-[A-Za-z0-9]{12,}|-----BEGIN [A-Z ]+PRIVATE KEY-----[\s\S]*?-----END [A-Z ]+PRIVATE KEY-----)"
)
_DISALLOWED_SQL_RE = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|GRANT|REVOKE|COPY|VACUUM|REINDEX|CLUSTER|LOCK|CALL|DO)\b",
    re.IGNORECASE,
)
_TEXT_EXTS = {
    ".py", ".txt", ".md", ".json", ".jsonl", ".csv", ".tsv", ".html", ".svg", ".xml", ".yaml", ".yml",
    ".log", ".sh", ".sql", ".css", ".js", ".ts", ".ini", ".cfg", "",
}


def scrub_text(text: str) -> str:
    return SECRET_VALUE_RE.sub("[REDACTED]", text)


def scrub_obj(obj: Any, key_hint: str = "") -> Any:
    if key_hint and SENSITIVE_KEY_RE.search(key_hint):
        return "[REDACTED]"
    if isinstance(obj, dict):
        return {k: scrub_obj(v, str(k)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [scrub_obj(v) for v in obj]
    if isinstance(obj, (bytes, bytearray, memoryview)):
        return f"<bytes:{len(obj)}>"
    if isinstance(obj, str):
        return scrub_text(obj)
    return obj


def safe_resolve_under(base: Path, rel: str) -> Path:
    base_resolved = base.resolve()
    target = (base_resolved / rel.lstrip("/")).resolve()
    if not target.is_relative_to(base_resolved):
        raise ValueError("path escapes allowed root")
    return target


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
        est = query_one(db_name, "SELECT n_live_tup FROM pg_stat_user_tables WHERE relid = to_regclass(%s)", (table,))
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


# --- WORM audit verification & inspection ---


def _chain_hash(prev_hash: str, payload_bytes: bytes) -> str:
    return "sha256:" + hashlib.sha256(prev_hash.encode("utf-8") + b"\n" + payload_bytes).hexdigest()


def _resolve_audit_uri(uri: str) -> Path | None:
    parsed = urlparse(uri)
    if parsed.scheme != "file":
        return None
    p = Path(parsed.path).resolve()
    return p if p.is_relative_to(AUDIT_DIR.resolve()) else None


def verify_worm_chain() -> dict[str, Any]:
    rows = query_all("conclave_app", "SELECT * FROM audit_export ORDER BY batch_seq ASC")
    head_file = AUDIT_DIR / "head.json"
    anchor: dict[str, Any] | None = None
    anchor_parse_error: str | None = None
    if head_file.is_file():
        try:
            loaded = json.loads(head_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                anchor = loaded
            else:
                anchor_parse_error = "head.json is not a JSON object"
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            anchor_parse_error = f"head.json is unreadable or corrupt: {exc}"
    expected_prev = GENESIS_HASH
    checked: list[dict[str, Any]] = []
    errors: list[str] = []
    for row in rows:
        err: str | None = None
        if row["prev_hash"] != expected_prev:
            err = f"prev_hash mismatch (expected {expected_prev[:20]}…)"
        else:
            p = _resolve_audit_uri(row["s3_uri"])
            if p is None or not p.is_file():
                err = "bundle file missing on local audit storage"
            elif (computed := _chain_hash(expected_prev, p.read_bytes())) != row["bundle_hash"]:
                err = f"SHA-256 tamper detected! computed={computed[:24]}…"
        if err:
            errors.append(f"batch {row['batch_seq']}: {err}")
        checked.append(
            {
                **{k: row[k] for k in ("batch_seq", "export_id", "record_count", "prev_hash", "bundle_hash", "s3_uri")},
                "ok": err is None,
                "error": err,
            }
        )
        expected_prev = row["bundle_hash"]
    anchor_ok, anchor_error = True, None
    if anchor_parse_error:
        anchor_ok, anchor_error = False, anchor_parse_error
    elif anchor is None:
        if rows:
            anchor_ok, anchor_error = False, "head.json anchor missing while audit_export contains batches"
    elif not rows:
        anchor_ok, anchor_error = False, "head.json exists but audit_export is empty (possible truncation)"
    elif anchor.get("bundle_hash") != expected_prev or anchor.get("batch_seq") != rows[-1]["batch_seq"]:
        anchor_ok = False
        anchor_error = f"DB head ({rows[-1]['batch_seq']}) != head.json ({anchor.get('batch_seq')})"
    if anchor_error:
        errors.append(anchor_error)
    return {
        "verified": not errors,
        "batch_count": len(rows),
        "head_anchor": anchor,
        "anchor_ok": anchor_ok,
        "anchor_error": anchor_error,
        "errors": errors,
        "batches": list(reversed(checked)),
    }


def list_audit_files() -> list[dict[str, Any]]:
    if not AUDIT_DIR.exists():
        return []
    return [
        {"rel_path": str(p.relative_to(AUDIT_DIR)), "size_bytes": p.stat().st_size, "mtime": p.stat().st_mtime}
        for p in sorted(AUDIT_DIR.rglob("*.jsonl"), reverse=True)[:100]
    ]


def read_audit_file(rel_path: str, limit: int = 200) -> list[dict[str, Any]]:
    p = safe_resolve_under(AUDIT_DIR, rel_path)
    if not p.is_file():
        raise FileNotFoundError(rel_path)
    n = max(1, min(int(limit), 5000))
    out = []
    for ln in p.read_text(encoding="utf-8", errors="replace").splitlines()[:n]:
        if ln.strip():
            try:
                out.append(scrub_obj(json.loads(ln)))
            except json.JSONDecodeError:
                out.append({"raw": scrub_text(ln)})
    return out


# --- Pi Durable harness JSONL inspection ---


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
                    m = model_list[0] if isinstance(model_list, list) and model_list and isinstance(model_list[0], dict) else None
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
        for k in ("turns", "tool_calls", "tool_errors", "input_tokens", "output_tokens", "cache_read", "cache_write", "total_tokens")
    }
    totals["harness_tasks"] = len(tasks)
    totals["total_cost"] = round(sum(t["total_cost"] for t in tasks), 6)
    denom = totals["input_tokens"] + totals["cache_read"] + totals["cache_write"]
    totals["cache_hit_pct"] = round(totals["cache_read"] / denom * 100, 1) if denom else 0.0
    return {"totals": totals, "tasks": sorted(tasks, key=lambda x: x["total_cost"], reverse=True)[:25]}


# --- Sandbox session & workspace inspection (work/ jail, never ctl/) ---


def _validate_sandbox_id(sandbox_id: str) -> str:
    if not _SANDBOX_ID_RE.fullmatch(sandbox_id) or sandbox_id in (".", ".."):
        raise ValueError(f"invalid sandbox_id: {sandbox_id}")
    return sandbox_id


def _has_ctl_component(parts: tuple[str, ...]) -> bool:
    return any(p.lower() == "ctl" for p in parts)


def _sandbox_work_root(sandbox_id: str) -> Path | None:
    _validate_sandbox_id(sandbox_id)
    if not SANDBOX_DIR.exists():
        return None
    raw_base = SANDBOX_DIR / sandbox_id
    if raw_base.is_symlink():
        return None
    base = safe_resolve_under(SANDBOX_DIR, sandbox_id)
    if not base.is_dir() or base.parent != SANDBOX_DIR.resolve():
        return None
    work = base / "work"
    if work.is_symlink():
        return None
    return work if work.is_dir() else base


def list_sandbox_sessions(limit: int = 50) -> list[dict[str, Any]]:
    return query_all(
        "conclave_sandbox",
        "SELECT session_id, scope_key, space_id, state, sandbox_id, started_by, cells, last_used_at "
        "FROM sandbox_session ORDER BY last_used_at DESC LIMIT %s",
        (max(1, min(int(limit), 300)),),
    )


def list_sandbox_files(sandbox_id: str) -> list[dict[str, Any]]:
    root = _sandbox_work_root(sandbox_id)
    if root is None:
        return []
    out = []
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        rel_parts = p.relative_to(root).parts
        if _has_ctl_component(rel_parts):
            continue
        out.append({"rel_path": "/".join(rel_parts), "size_bytes": p.stat().st_size, "ext": p.suffix.lower()})
        if len(out) >= 300:
            break
    return out


def read_sandbox_file(sandbox_id: str, rel_path: str, max_bytes: int = 120_000) -> dict[str, Any]:
    root = _sandbox_work_root(sandbox_id)
    if root is None:
        raise FileNotFoundError(sandbox_id)
    raw_parts = Path(rel_path.lstrip("/")).parts
    if _has_ctl_component(raw_parts):
        raise FileNotFoundError(rel_path)
    raw_target = root / rel_path.lstrip("/")
    if raw_target.is_symlink():
        raise FileNotFoundError(rel_path)
    target = safe_resolve_under(root, rel_path)
    if _has_ctl_component(target.relative_to(root.resolve()).parts):
        raise FileNotFoundError(rel_path)
    if not target.is_file():
        raise FileNotFoundError(rel_path)
    st = target.stat()
    if target.suffix.lower() not in _TEXT_EXTS:
        return {"rel_path": rel_path, "size_bytes": st.st_size, "binary": True, "content": f"<binary {st.st_size:,} B>"}
    raw = target.read_bytes()
    return {
        "rel_path": rel_path,
        "size_bytes": st.st_size,
        "binary": False,
        "truncated": len(raw) > max_bytes,
        "content": scrub_text(raw[:max_bytes].decode("utf-8", errors="replace")),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="conclave-obs", description="Local WORM audit, harness, sandbox & read-only SQL inspector")
    sub = ap.add_subparsers(dest="group", required=True)

    au = sub.add_parser("audit", help="WORM audit chain verifier & bundle inspector")
    au_s = au.add_subparsers(dest="cmd", required=True)
    au_s.add_parser("verify")
    au_s.add_parser("list")
    au_cat = au_s.add_parser("cat")
    au_cat.add_argument("rel_path")
    au_cat.add_argument("--limit", type=int, default=200)

    ha = sub.add_parser("harness", help="Pi Durable harness JSONL token/cost analytics")
    ha_s = ha.add_subparsers(dest="cmd", required=True)
    ha_s.add_parser("stats")
    ha_show = ha_s.add_parser("show")
    ha_show.add_argument("task_id")

    sb = sub.add_parser("sandbox", help="Sandbox session & path-jailed workspace inspector")
    sb_s = sb.add_subparsers(dest="cmd", required=True)
    sb_s.add_parser("sessions")
    sb_ls = sb_s.add_parser("ls")
    sb_ls.add_argument("sandbox_id")
    sb_cat = sb_s.add_parser("cat")
    sb_cat.add_argument("sandbox_id")
    sb_cat.add_argument("rel_path")

    sq = sub.add_parser("sql", help="Run a strictly read-only SQL query via conclave_observer")
    sq.add_argument("database", choices=CONCLAVE_DATABASES)
    sq.add_argument("query")
    sq.add_argument("--max-rows", type=int, default=250)

    args = ap.parse_args(argv)
    try:
        if args.group == "audit":
            out = (
                verify_worm_chain()
                if args.cmd == "verify"
                else list_audit_files()
                if args.cmd == "list"
                else read_audit_file(args.rel_path, args.limit)
            )
            print(json.dumps(out, indent=2, allow_nan=False))
            return 0 if (args.cmd != "verify" or out["verified"]) else 1
        if args.group == "harness":
            out = harness_stats() if args.cmd == "stats" else summarize_harness(args.task_id)
        elif args.group == "sandbox":
            out = (
                list_sandbox_sessions()
                if args.cmd == "sessions"
                else list_sandbox_files(args.sandbox_id)
                if args.cmd == "ls"
                else read_sandbox_file(args.sandbox_id, args.rel_path)
            )
        else:
            out = run_readonly_sql(args.database, args.query, args.max_rows)
        print(json.dumps(out, indent=2, allow_nan=False))
        return 0
    except (ValueError, FileNotFoundError, psycopg.Error, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
