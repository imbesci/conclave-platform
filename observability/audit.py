"""WORM Audit trail explorer & cryptographic SHA-256 hash-chain verifier."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .config import AUDIT_DIR, safe_resolve_under, scrub_obj
from .db import query_all

GENESIS_HASH = "sha256:" + ("0" * 64)


def _chain_hash(prev_hash: str, payload_bytes: bytes) -> str:
    h = hashlib.sha256()
    h.update(prev_hash.encode("utf-8"))
    h.update(b"\n")
    h.update(payload_bytes)
    return "sha256:" + h.hexdigest()


def _resolve_audit_uri(uri: str) -> Path | None:
    parsed = urlparse(uri)
    if parsed.scheme != "file":
        return None
    p = Path(parsed.path).resolve()
    if not p.is_relative_to(AUDIT_DIR.resolve()):
        return None
    return p


def read_head_anchor() -> dict[str, Any] | None:
    head = AUDIT_DIR / "head.json"
    if not head.is_file():
        return None
    try:
        return json.loads(head.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def verify_worm_chain() -> dict[str, Any]:
    """Verify every exported WORM batch from genesis through head.json anchor."""
    rows = query_all("conclave_app", "SELECT * FROM audit_export ORDER BY batch_seq ASC")
    anchor = read_head_anchor()
    expected_prev = GENESIS_HASH
    checked: list[dict[str, Any]] = []
    errors: list[str] = []

    for row in rows:
        item = {
            "batch_seq": row["batch_seq"],
            "export_id": row["export_id"],
            "record_count": row["record_count"],
            "prev_hash": row["prev_hash"],
            "bundle_hash": row["bundle_hash"],
            "s3_uri": row["s3_uri"],
            "ok": True,
            "error": None,
        }
        if row["prev_hash"] != expected_prev:
            item["ok"] = False
            item["error"] = f"prev_hash mismatch (expected {expected_prev[:20]}…)"
            errors.append(f"batch {row['batch_seq']}: {item['error']}")
        else:
            bundle_path = _resolve_audit_uri(row["s3_uri"])
            if bundle_path is None or not bundle_path.is_file():
                item["ok"] = False
                item["error"] = "bundle file missing on local audit storage"
                errors.append(f"batch {row['batch_seq']}: {item['error']}")
            else:
                payload = bundle_path.read_bytes()
                computed = _chain_hash(expected_prev, payload)
                if computed != row["bundle_hash"]:
                    item["ok"] = False
                    item["error"] = f"SHA-256 tamper detected! computed={computed[:24]}…"
                    errors.append(f"batch {row['batch_seq']}: {item['error']}")
        expected_prev = row["bundle_hash"]
        checked.append(item)

    anchor_ok = True
    anchor_error = None
    if anchor:
        if not rows:
            anchor_ok = False
            anchor_error = "external head.json exists but audit_export table is empty (possible truncation)"
            errors.append(anchor_error)
        elif anchor.get("bundle_hash") != expected_prev or anchor.get("batch_seq") != rows[-1]["batch_seq"]:
            anchor_ok = False
            anchor_error = f"DB head ({rows[-1]['batch_seq']}/{expected_prev[:18]}…) != head.json ({anchor.get('batch_seq')}/{str(anchor.get('bundle_hash', ''))[:18]}…)"
            errors.append(anchor_error)

    return {
        "verified": len(errors) == 0,
        "batch_count": len(rows),
        "head_anchor": anchor,
        "anchor_ok": anchor_ok,
        "anchor_error": anchor_error,
        "errors": errors,
        "batches": list(reversed(checked)),
    }


def read_export_bundle(export_id: str, limit: int = 200, offset: int = 0) -> dict[str, Any]:
    rows = query_all("conclave_app", "SELECT * FROM audit_export WHERE export_id = %s", (export_id,))
    if not rows:
        raise FileNotFoundError(f"audit export not found: {export_id}")
    row = rows[0]
    p = _resolve_audit_uri(row["s3_uri"])
    if p is None or not p.is_file():
        raise FileNotFoundError("audit bundle file not found on disk")
    manifest = None
    mpath = p.with_suffix(".manifest.json")
    if mpath.is_file():
        try:
            manifest = json.loads(mpath.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            manifest = None

    lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    total = len(lines)
    sliced = lines[offset : offset + max(1, min(limit, 500))]
    records = []
    for ln in sliced:
        if not ln.strip():
            continue
        try:
            records.append(scrub_obj(json.loads(ln)))
        except json.JSONDecodeError:
            records.append({"raw": ln})

    # Verify this single bundle hash against its recorded prev_hash
    computed = _chain_hash(row["prev_hash"], p.read_bytes())
    return {
        "export": row,
        "manifest": manifest,
        "hash_verified": computed == row["bundle_hash"],
        "total_lines": total,
        "offset": offset,
        "records": records,
    }


def list_audit_files() -> list[dict[str, Any]]:
    if not AUDIT_DIR.exists():
        return []
    out = []
    for p in sorted(AUDIT_DIR.rglob("*.jsonl"), reverse=True)[:100]:
        rel = str(p.relative_to(AUDIT_DIR))
        st = p.stat()
        out.append({"rel_path": rel, "size_bytes": st.st_size, "mtime": st.st_mtime})
    return out


def read_audit_file(rel_path: str, limit: int = 200) -> list[dict[str, Any]]:
    p = safe_resolve_under(AUDIT_DIR, rel_path)
    if not p.is_file():
        raise FileNotFoundError(rel_path)
    out = []
    for ln in p.read_text(encoding="utf-8", errors="replace").splitlines()[:limit]:
        if ln.strip():
            try:
                out.append(scrub_obj(json.loads(ln)))
            except json.JSONDecodeError:
                out.append({"raw": ln})
    return out
