"""Conclave unified diagnostic & trace investigation CLI.

Correlates W3C ``trace_id`` across OTLP/Tempo spans, structured JSON service logs, PostgreSQL entities/audit
trails, Pi Durable harness transcripts, and sandbox workspaces into one causal timeline for humans and AI.
"""

from __future__ import annotations

import argparse
import base64
import datetime
import decimal
import hashlib
import heapq
import http.client
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.request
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
LOGS_DIR = STATE_DIR / "logs"
OBS_PORT = int(os.environ.get("CONCLAVE_OBS_PORT", "3000"))

_TRACE_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_TRACEPARENT_RE = re.compile(r"^[0-9a-f]{2}-([0-9a-f]{32})-[0-9a-f]{16}-[0-9a-f]{2}$")
_XRAY_TRACE_RE = re.compile(r"^1-([0-9a-f]{8})-([0-9a-f]{24})$")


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
_DSN_PASSWORD_RE = re.compile(r"([a-zA-Z][a-zA-Z0-9+.\-]*://[^:\s/@]*:)[^@\s/]+(@)")
_WEBHOOK_PATH_RE = re.compile(r"(/(?:webhookb2|webhooks|IncomingWebhook|hooks))/[^\s\"'?#]+", re.IGNORECASE)
_URL_QUERY_IN_TEXT_RE = re.compile(r"(https?://[^\s\"'<>)}\]?#]+)\?[^\s\"'<>)}\]#]+")
_PG_DETAIL_LINE_RE = re.compile(r"(?im)((?:^|\\n)\s*(?:DETAIL|CONTEXT):\s*)[^\n\\]*")
_PG_KEY_DETAIL_RE = re.compile(r"(?i)(Key\s*)\([^)]*\)=\([^)]*\)")
_PG_FAILING_ROW_RE = re.compile(r"(?i)(Failing row contains\s*)\([^)]*\)")
_PYDANTIC_INPUT_RE = re.compile(r"(input_value=).*?(?=,\s*input_type=|\])", re.DOTALL)
SECRET_VALUE_RE = re.compile(
    r"(Bearer\s+[A-Za-z0-9._\-]{12,}|"
    r"eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}|"
    r"(?:AKIA|ASIA|AIDA|AROA)[0-9A-Z]{16}|"
    r"sk-or-v1-[A-Za-z0-9]{10,}|"
    r"sk-[A-Za-z0-9_\-]{20,}|"
    r"gh[pousr]_[A-Za-z0-9]{20,}|"
    r"xox[baprs]-[A-Za-z0-9\-]{10,}|"
    r"-----BEGIN [A-Z ]+PRIVATE KEY-----[\s\S]*?-----END [A-Z ]+PRIVATE KEY-----)"
)
_MAX_TEMPO_BYTES = 5 * 1024 * 1024
_DISALLOWED_SQL_RE = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|GRANT|REVOKE|COPY|VACUUM|REINDEX|CLUSTER|LOCK|CALL|DO)\b",
    re.IGNORECASE,
)
_TEXT_EXTS = {
    ".py",
    ".txt",
    ".md",
    ".json",
    ".jsonl",
    ".csv",
    ".tsv",
    ".html",
    ".svg",
    ".xml",
    ".yaml",
    ".yml",
    ".log",
    ".sh",
    ".sql",
    ".css",
    ".js",
    ".ts",
    ".ini",
    ".cfg",
    "",
}


def scrub_text(text: str) -> str:
    out = _DSN_PASSWORD_RE.sub(r"\1[REDACTED]\2", text)
    out = _WEBHOOK_PATH_RE.sub(r"\1/[REDACTED]", out)
    out = _URL_QUERY_IN_TEXT_RE.sub(r"\1?[REDACTED]", out)
    out = _PG_DETAIL_LINE_RE.sub(r"\1[REDACTED]", out)
    out = _PG_KEY_DETAIL_RE.sub(r"\1([REDACTED])=([REDACTED])", out)
    out = _PG_FAILING_ROW_RE.sub(r"\1([REDACTED])", out)
    out = _PYDANTIC_INPUT_RE.sub(r"\1[REDACTED]", out)
    return SECRET_VALUE_RE.sub("[REDACTED]", out)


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
                **{
                    k: row[k]
                    for k in ("batch_seq", "export_id", "record_count", "prev_hash", "bundle_hash", "s3_uri")
                },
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
        {
            "rel_path": str(p.relative_to(AUDIT_DIR)),
            "size_bytes": p.stat().st_size,
            "mtime": p.stat().st_mtime,
        }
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
        return {
            "rel_path": rel_path,
            "size_bytes": st.st_size,
            "binary": True,
            "content": f"<binary {st.st_size:,} B>",
        }
    raw = target.read_bytes()
    return {
        "rel_path": rel_path,
        "size_bytes": st.st_size,
        "binary": False,
        "truncated": len(raw) > max_bytes,
        "content": scrub_text(raw[:max_bytes].decode("utf-8", errors="replace")),
    }


def normalize_trace_id(raw: str) -> str:
    """Accept a 32-hex W3C trace_id, a full W3C traceparent, or an AWS X-Ray trace ID (1-8hex-24hex)."""
    cleaned = raw.strip().lower()
    if _TRACE_ID_RE.fullmatch(cleaned) and cleaned != "0" * 32:
        return cleaned
    m = _TRACEPARENT_RE.fullmatch(cleaned)
    if m and m.group(1) != "0" * 32:
        return m.group(1)
    xm = _XRAY_TRACE_RE.fullmatch(cleaned)
    if xm:
        tid = xm.group(1) + xm.group(2)
        if tid != "0" * 32:
            return tid
    raise ValueError(f"invalid trace_id / traceparent / X-Ray ID: {raw!r}")


def _decode_otlp_id(val: Any) -> str:
    if not val:
        return ""
    s = str(val).strip()
    if re.fullmatch(r"[0-9a-fA-F]{16}|[0-9a-fA-F]{32}", s):
        return s.lower()
    try:
        return base64.b64decode(s).hex()
    except Exception:
        return s


def _otlp_attrs(items: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if not isinstance(items, list):
        return out
    for it in items:
        if not isinstance(it, dict) or "key" not in it:
            continue
        k = str(it["key"])
        v = it.get("value")
        if isinstance(v, dict):
            for vt in ("stringValue", "intValue", "doubleValue", "boolValue"):
                if vt in v:
                    out[k] = v[vt]
                    break
            else:
                out[k] = v
        else:
            out[k] = v
    return scrub_obj(out)


def _read_bounded_json(resp: Any, limit: int = _MAX_TEMPO_BYTES) -> Any:
    raw = resp.read(limit + 1)
    if len(raw) > limit:
        raise ValueError(f"Tempo response exceeded {limit} byte cap")
    return json.loads(raw.decode("utf-8", errors="replace"))


def fetch_tempo_trace(trace_id: str) -> tuple[bool, list[dict[str, Any]]]:
    """Query local Grafana Tempo for OTLP spans matching ``trace_id``. Returns ``(available, spans)``."""
    base = f"http://127.0.0.1:{OBS_PORT}"
    try:
        with urllib.request.urlopen(f"{base}/api/datasources", timeout=2) as r:
            ds_list = _read_bounded_json(r, limit=1 * 1024 * 1024)
    except (OSError, http.client.HTTPException, ValueError):
        return False, []
    tempo_uid = next(
        (
            str(d.get("uid"))
            for d in (ds_list if isinstance(ds_list, list) else [])
            if isinstance(d, dict) and d.get("type") == "tempo"
        ),
        None,
    )
    if not tempo_uid:
        return False, []
    try:
        url = f"{base}/api/datasources/proxy/uid/{tempo_uid}/api/traces/{trace_id}"
        with urllib.request.urlopen(url, timeout=3) as r:
            raw = _read_bounded_json(r, limit=_MAX_TEMPO_BYTES)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return True, []
        return False, []
    except (OSError, http.client.HTTPException, ValueError):
        return False, []

    spans: list[dict[str, Any]] = []
    for batch in raw.get("batches") or []:
        res_attrs = _otlp_attrs((batch.get("resource") or {}).get("attributes"))
        svc = str(res_attrs.get("service.name") or "unknown")
        for ss in batch.get("scopeSpans") or batch.get("instrumentationLibrarySpans") or []:
            for sp in ss.get("spans") or []:
                st_ns = int(sp.get("startTimeUnixNano") or 0)
                en_ns = int(sp.get("endTimeUnixNano") or st_ns)
                st_iso = (
                    datetime.datetime.fromtimestamp(st_ns / 1e9, tz=datetime.UTC).strftime(
                        "%Y-%m-%dT%H:%M:%S.%f"
                    )[:-3]
                    + "Z"
                    if st_ns
                    else ""
                )
                status = sp.get("status") or {}
                spans.append(
                    {
                        "trace_id": _decode_otlp_id(sp.get("traceId")) or trace_id,
                        "span_id": _decode_otlp_id(sp.get("spanId")),
                        "parent_span_id": _decode_otlp_id(sp.get("parentSpanId")),
                        "service": svc,
                        "name": str(sp.get("name") or ""),
                        "start_ts": st_iso,
                        "duration_ms": round(max(0, en_ns - st_ns) / 1e6, 2),
                        "status": str(status.get("code") or "UNSET"),
                        "error_message": scrub_text(str(status.get("message") or "")) or None,
                        "attributes": _otlp_attrs(sp.get("attributes")),
                    }
                )
    spans.sort(key=lambda s: s["start_ts"])
    return True, spans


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


def investigate_trace(raw_trace_id: str, *, include_db: bool = True, log_limit: int = 500) -> dict[str, Any]:
    """Assemble one unified causal timeline for a single W3C ``trace_id`` across spans, logs, DB, and harness."""
    tid = normalize_trace_id(raw_trace_id)
    tempo_ok, spans = fetch_tempo_trace(tid)
    logs = query_logs(trace_id=tid, limit=log_limit)
    db_errors: dict[str, str] = {}
    db_rows = query_db_by_trace_id(tid, errors=db_errors) if include_db else {}

    task_ids: set[str] = set()
    services: set[str] = set()
    for sp in spans:
        services.add(sp["service"])
        for k in ("conclave.task_id", "conclave.root_task_id"):
            val = sp.get("attributes", {}).get(k)
            if isinstance(val, str) and val:
                task_ids.add(val)
    for rec in logs:
        if rec.get("service"):
            services.add(str(rec["service"]))
        for k in ("task_id", "root_task_id"):
            val = rec.get(k)
            if isinstance(val, str) and val:
                task_ids.add(val)
    for group in db_rows.values():
        for r in group:
            for k in ("task_id", "root_task_id"):
                val = r.get(k)
                if isinstance(val, str) and val:
                    task_ids.add(val)

    harness_summaries: dict[str, dict[str, Any]] = {}
    for task_id in sorted(task_ids):
        if _SANDBOX_ID_RE.fullmatch(task_id):
            try:
                harness_summaries[task_id] = summarize_harness(task_id)
            except (FileNotFoundError, ValueError):
                pass

    timeline: list[dict[str, Any]] = []
    for sp in spans:
        timeline.append(
            {
                "ts": sp["start_ts"],
                "source": "span",
                "service": sp["service"],
                "span_id": sp["span_id"],
                "parent_span_id": sp["parent_span_id"],
                "name": sp["name"],
                "duration_ms": sp["duration_ms"],
                "status": sp["status"],
                **({"error": sp["error_message"]} if sp.get("error_message") else {}),
            }
        )
    for rec in logs:
        timeline.append(
            {
                "ts": rec.get("ts") or "",
                "source": "log",
                "service": rec.get("service") or "unknown",
                "level": rec.get("level") or "INFO",
                "span_id": rec.get("span_id"),
                **({"event": rec["event"]} if rec.get("event") else {}),
                "msg": rec.get("msg") or "",
                **({"http": rec["http"]} if rec.get("http") else {}),
                **({"error": rec["error"]} if rec.get("error") else {}),
            }
        )
    for tbl, rows in db_rows.items():
        for r in rows:
            ts = r.get("recorded_at") or r.get("occurred_at") or r.get("created_at") or ""
            timeline.append({"ts": str(ts), "source": f"db.{tbl}", "record": r})
    timeline.sort(key=lambda item: str(item.get("ts") or ""))

    error_count = sum(1 for rec in logs if str(rec.get("level", "")).upper() in ("ERROR", "CRITICAL")) + sum(
        1 for sp in spans if "ERROR" in str(sp.get("status", "")).upper()
    )
    return {
        "trace_id": tid,
        "xray_trace_id": f"1-{tid[:8]}-{tid[8:]}",
        "summary": {
            "tempo_available": tempo_ok,
            "services": sorted(services),
            "span_count": len(spans),
            "log_count": len(logs),
            "error_count": error_count,
            "task_ids": sorted(task_ids),
            "db_counts": {k: len(v) for k, v in db_rows.items()},
            **({"db_errors": db_errors} if db_errors else {}),
        },
        "timeline": timeline,
        "spans": spans,
        "logs": logs,
        "database": db_rows,
        "harness": harness_summaries,
    }


def investigate_task(task_id: str) -> dict[str, Any]:
    """Resolve a ``task_id`` to its W3C ``trace_id``(s) and return full correlated diagnostics."""
    rows = _safe_db_query(
        "conclave_app",
        "SELECT task_id, root_task_id, space_id, epoch, agent_role, purpose, status, trace_id, traceparent, created_at, ended_at "
        "FROM task WHERE task_id = %s OR root_task_id = %s ORDER BY created_at ASC LIMIT 50",
        (task_id, task_id),
    )
    task_logs = query_logs(task_id=task_id, limit=500)
    trace_ids: list[str] = []
    for r in rows:
        tid = r.get("trace_id")
        if tid and tid not in trace_ids:
            trace_ids.append(str(tid))
    for rec in task_logs:
        tid = rec.get("trace_id")
        if tid and tid not in trace_ids:
            trace_ids.append(str(tid))
    harness_info: dict[str, Any] | None = None
    if _SANDBOX_ID_RE.fullmatch(task_id):
        try:
            harness_info = summarize_harness(task_id)
        except (FileNotFoundError, ValueError):
            harness_info = None
    traces = [investigate_trace(tid) for tid in trace_ids[:5]]
    return {
        "task_id": task_id,
        "trace_ids": trace_ids,
        "tasks": rows,
        "harness": harness_info,
        "logs": task_logs,
        "traces": traces,
    }


def render_trace_tree(report: dict[str, Any]) -> str:
    """Format an ``investigate_trace`` report as a crisp, human- and AI-readable causal timeline."""
    s = report["summary"]
    lines = [
        f"Trace:    {report['trace_id']}  (X-Ray: {report.get('xray_trace_id', '')})",
        f"Services: {', '.join(s['services']) or '(none)'}",
        f"Counts:   spans={s['span_count']} logs={s['log_count']} errors={s['error_count']} db={s['db_counts']}",
    ]
    if s["task_ids"]:
        lines.append(f"Tasks:    {', '.join(s['task_ids'])}")
    lines.append("")
    lines.append("Timeline:")
    for item in report["timeline"]:
        ts = str(item.get("ts") or "")
        t_short = ts[11:23] if len(ts) >= 23 else ts
        src = item["source"]
        if src == "span":
            dur = f"{item.get('duration_ms', 0)}ms"
            err = f" ERROR={item['error']}" if item.get("error") else ""
            lines.append(
                f"  {t_short} [SPAN] {item['service']:<22} {item['name']} ({dur}) [{item['status']}]{err}"
            )
        elif src == "log":
            ev = f" {item['event']}" if item.get("event") else ""
            err = (
                f" ERR={item['error'].get('type')}:{item['error'].get('message')}"
                if isinstance(item.get("error"), dict)
                else ""
            )
            lines.append(f"  {t_short} [{item['level'][:3]:<4}] {item['service']:<22}{ev} {item['msg']}{err}")
        else:
            rec = item.get("record") or {}
            brief = " ".join(
                f"{k}={v}"
                for k, v in rec.items()
                if k
                in (
                    "stream",
                    "record_id",
                    "op",
                    "task_id",
                    "launch_id",
                    "approval_id",
                    "tool",
                    "decision",
                    "status",
                    "event_kind",
                    "outbox_id",
                )
                and v is not None
            )
            lines.append(f"  {t_short} [{src:<16}] {brief}")
    if report.get("harness"):
        lines.append("")
        lines.append("Harness:")
        for tid, h in report["harness"].items():
            lines.append(
                f"  {tid}: status={h['terminal_status']} turns={h['turns']} tools={h['tool_calls']} "
                f"errors={h['tool_errors']} tokens={h['total_tokens']} cost=${h['total_cost']}"
            )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="conclave-obs",
        description="Unified W3C trace, structured log, WORM audit, harness, sandbox & read-only SQL inspector",
    )
    sub = ap.add_subparsers(dest="group", required=True)

    tr = sub.add_parser(
        "trace", help="Investigate one W3C trace_id across spans, structured logs, DB & harness"
    )
    tr.add_argument("trace_id", help="32-hex W3C trace_id, full traceparent, or AWS X-Ray trace ID")
    tr.add_argument("--format", choices=("json", "tree"), default="json")
    tr.add_argument("--no-db", action="store_true", help="skip PostgreSQL lookup")

    tk = sub.add_parser(
        "task", help="Resolve a task_id to its W3C trace(s), logs, DB records, and harness stats"
    )
    tk.add_argument("task_id")
    tk.add_argument("--format", choices=("json", "tree"), default="json")

    lg = sub.add_parser("logs", help="Query structured JSON logs across all local Conclave services")
    lg.add_argument("--trace-id", default=None)
    lg.add_argument("--task-id", default=None)
    lg.add_argument("--service", default=None)
    lg.add_argument("--level", default=None)
    lg.add_argument("--event", default=None)
    lg.add_argument("--limit", type=int, default=200)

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

    sv = sub.add_parser("serve", help="Run the local Agent Plinko observability web UI on its own port")
    sv.add_argument("--host", default=os.environ.get("CONCLAVE_OBS_UI_HOST", "127.0.0.1"))
    sv.add_argument("--port", type=int, default=int(os.environ.get("CONCLAVE_OBS_UI_PORT", "8095")))

    args = ap.parse_args(argv)
    try:
        if args.group == "serve":
            from observability.server import serve

            serve(host=args.host, port=args.port)
            return 0
        if args.group == "trace":
            report = investigate_trace(args.trace_id, include_db=not args.no_db)
            if args.format == "tree":
                print(render_trace_tree(report))
            else:
                print(json.dumps(report, indent=2, allow_nan=False))
            return 0
        if args.group == "task":
            report = investigate_task(args.task_id)
            if args.format == "tree" and report["traces"]:
                print("\n\n".join(render_trace_tree(t) for t in report["traces"]))
            else:
                print(json.dumps(report, indent=2, allow_nan=False))
            return 0
        if args.group == "logs":
            out = query_logs(
                trace_id=args.trace_id,
                task_id=args.task_id,
                service=args.service,
                level=args.level,
                event=args.event,
                limit=args.limit,
            )
            print(json.dumps(out, indent=2, allow_nan=False))
            return 0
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
