from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from observability.databases import query_all
from observability.safe_paths import safe_resolve_under
from observability.scrubbing import scrub_obj, scrub_text
from observability.settings import AUDIT_DIR

GENESIS_HASH = "sha256:" + ("0" * 64)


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
