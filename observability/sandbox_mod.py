"""Sandbox session & execution inspector and path-jailed workspace / Python cell browser.

Shows sessions and sandboxes separately (one session can outlive multiple sandboxes across idle pause/restore cycles).
Never queries ``sandbox_worker`` or reads the local supervisor control directory (``ctl/``).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .config import SANDBOX_DIR, safe_resolve_under, scrub_text
from .db import query_all, query_one, query_scalar


def has_sessions_table() -> bool:
    try:
        return bool(
            query_scalar(
                "conclave_sandbox",
                "SELECT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = 'public' AND table_name = 'sandbox_session')",
            )
        )
    except Exception:  # noqa: BLE001 - tolerate pre-0003 databases or unavailable store
        return False


def has_blob_table() -> bool:
    try:
        return bool(
            query_scalar(
                "conclave_sandbox",
                "SELECT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = 'public' AND table_name = 'sandbox_blob')",
            )
        )
    except Exception:  # noqa: BLE001
        return False


def _work_root(sandbox_id: str) -> Path | None:
    """Resolve the sandbox's work directory only (never exposing sibling ``ctl/`` supervisor directory)."""
    if not SANDBOX_DIR.exists():
        return None
    try:
        base = safe_resolve_under(SANDBOX_DIR, sandbox_id)
    except ValueError:
        return None
    if not base.is_dir():
        return None
    work = base / "work"
    return work if work.is_dir() else base


def list_sessions(state: str | None = None, limit: int = 120) -> list[dict[str, Any]]:
    if not has_sessions_table():
        return []
    where = ""
    params: list[Any] = []
    if state:
        where = "WHERE s.state = %s"
        params.append(state)
    params.append(max(1, min(limit, 300)))
    blob_col = (
        "(SELECT count(*) FROM sandbox_blob bl WHERE bl.session_id = s.session_id AND bl.uploaded) AS blob_count,"
        if has_blob_table()
        else "0 AS blob_count,"
    )
    return query_all(
        "conclave_sandbox",
        f"""
        SELECT s.*,
               b.status AS sandbox_status,
               b.backend AS sandbox_backend,
               {blob_col}
               (SELECT count(*) FROM sandbox_input i WHERE i.session_id = s.session_id) AS input_count,
               (SELECT count(*) FROM sandbox_lease l WHERE l.session_id = s.session_id AND l.expires_at > now()) AS active_leases,
               (SELECT count(*) FROM sandbox_event e WHERE e.session_id = s.session_id) AS event_count
        FROM sandbox_session s
        LEFT JOIN sandbox b ON b.sandbox_id = s.sandbox_id
        {where}
        ORDER BY s.last_used_at DESC
        LIMIT %s
        """,
        params,
    )


def get_session_detail(session_id: str) -> dict[str, Any] | None:
    if not has_sessions_table():
        return None
    sess = query_one(
        "conclave_sandbox", "SELECT * FROM sandbox_session WHERE session_id = %s", (session_id,)
    )
    if not sess:
        return None
    sbx = (
        query_one("conclave_sandbox", "SELECT * FROM sandbox WHERE sandbox_id = %s", (sess["sandbox_id"],))
        if sess.get("sandbox_id")
        else None
    )
    inputs = query_all(
        "conclave_sandbox",
        "SELECT * FROM sandbox_input WHERE session_id = %s ORDER BY at ASC",
        (session_id,),
    )
    cells = query_all(
        "conclave_sandbox",
        "SELECT cell_ref, task_id, code, at FROM sandbox_cell WHERE session_id = %s ORDER BY at DESC LIMIT 40",
        (session_id,),
    )
    leases = query_all(
        "conclave_sandbox",
        "SELECT lease_id, kind, task_id, tool, at, expires_at FROM sandbox_lease WHERE session_id = %s ORDER BY at DESC",
        (session_id,),
    )
    tasks = query_all(
        "conclave_sandbox",
        "SELECT root_task_id, label_ids, inputs, notice_seen, first_at FROM sandbox_session_task WHERE session_id = %s ORDER BY first_at ASC",
        (session_id,),
    )
    events = query_all(
        "conclave_sandbox",
        "SELECT * FROM (SELECT * FROM sandbox_event WHERE session_id = %s ORDER BY at DESC LIMIT 200) e ORDER BY at ASC",
        (session_id,),
    )
    blob_stats = (
        query_one(
            "conclave_sandbox",
            """SELECT count(*) FILTER (WHERE uploaded) AS uploaded_blobs,
                      coalesce(sum(bytes) FILTER (WHERE uploaded), 0) AS stored_bytes,
                      count(*) FILTER (WHERE not uploaded OR last_ref_seq < %s) AS pending_gc_blobs
               FROM sandbox_blob WHERE session_id = %s""",
            (int(sess.get("save_seq") or 0), session_id),
        )
        if has_blob_table()
        else {"uploaded_blobs": 0, "stored_bytes": 0, "pending_gc_blobs": 0}
    )
    return {
        "session": sess,
        "sandbox": sbx,
        "inputs": inputs,
        "cells": cells,
        "leases": leases,
        "tasks": tasks,
        "events": events,
        "blob_stats": blob_stats or {"uploaded_blobs": 0, "stored_bytes": 0, "pending_gc_blobs": 0},
    }


def list_sessions_for_task(root_task_id: str) -> list[dict[str, Any]]:
    if not has_sessions_table():
        return []
    return query_all(
        "conclave_sandbox",
        """
        SELECT DISTINCT s.*
        FROM sandbox_session s
        LEFT JOIN sandbox_session_task st ON st.session_id = s.session_id
        WHERE s.root_task_id = %s OR st.root_task_id = %s
        ORDER BY s.created_at ASC
        """,
        (root_task_id, root_task_id),
    )


def list_sandboxes(status: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    where = ""
    params: list[Any] = []
    if status:
        where = "WHERE s.status = %s"
        params.append(status)
    params.append(max(1, min(limit, 300)))
    if has_sessions_table():
        rows = query_all(
            "conclave_sandbox",
            f"""
            SELECT s.*,
                   sess.session_id,
                   sess.scope_key,
                   sess.state AS session_state,
                   (SELECT count(*) FROM sandbox_event e WHERE e.sandbox_id = s.sandbox_id) AS event_count
            FROM sandbox s
            LEFT JOIN sandbox_session sess ON sess.sandbox_id = s.sandbox_id
            {where}
            ORDER BY s.last_used_at DESC
            LIMIT %s
            """,
            params,
        )
    else:
        rows = query_all(
            "conclave_sandbox",
            f"""
            SELECT s.*,
                   (SELECT count(*) FROM sandbox_event e WHERE e.sandbox_id = s.sandbox_id) AS event_count
            FROM sandbox s
            {where}
            ORDER BY s.last_used_at DESC
            LIMIT %s
            """,
            params,
        )
    for r in rows:
        r["has_workspace_dir"] = _work_root(r["sandbox_id"]) is not None
    return rows


def get_sandbox_detail(sandbox_id: str) -> dict[str, Any] | None:
    sbx = query_one("conclave_sandbox", "SELECT * FROM sandbox WHERE sandbox_id = %s", (sandbox_id,))
    if not sbx:
        return None
    sess = (
        query_one("conclave_sandbox", "SELECT * FROM sandbox_session WHERE sandbox_id = %s", (sandbox_id,))
        if has_sessions_table()
        else None
    )
    events = query_all(
        "conclave_sandbox",
        "SELECT * FROM sandbox_event WHERE sandbox_id = %s ORDER BY at ASC",
        (sandbox_id,),
    )
    files = list_sandbox_files(sandbox_id)
    return {"sandbox": sbx, "session": sess, "events": events, "files": files}


def list_sandbox_files(sandbox_id: str) -> list[dict[str, Any]]:
    root = _work_root(sandbox_id)
    if root is None:
        return []
    out: list[dict[str, Any]] = []
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        rel = str(p.relative_to(root))
        if rel == "ctl" or rel.startswith("ctl/"):
            continue
        try:
            st = p.stat()
        except OSError:
            continue
        out.append(
            {
                "rel_path": rel,
                "size_bytes": st.st_size,
                "mtime": st.st_mtime,
                "ext": p.suffix.lower(),
                "is_cell": rel.startswith(".conclave/cells/") or "/.conclave/cells/" in rel,
            }
        )
        if len(out) >= 300:
            break
    return out


_TEXT_EXTS = {
    ".py", ".txt", ".md", ".json", ".jsonl", ".csv", ".tsv", ".html", ".svg", ".xml", ".yaml", ".yml",
    ".log", ".sh", ".sql", ".css", ".js", ".ts", ".ini", ".cfg", "",
}


def read_sandbox_file(sandbox_id: str, rel_path: str, max_bytes: int = 120_000) -> dict[str, Any]:
    root = _work_root(sandbox_id)
    if root is None:
        raise FileNotFoundError(rel_path)
    target: Path = safe_resolve_under(root, rel_path)
    if root.name != "work" and target.relative_to(root.resolve()).parts[:1] == ("ctl",):
        raise FileNotFoundError(rel_path)  # older sandboxes keep their work next to the supervisor's own folder
    if not target.is_file() or target.is_symlink():
        raise FileNotFoundError(rel_path)
    st = target.stat()
    ext = target.suffix.lower()
    if ext not in _TEXT_EXTS:
        return {
            "rel_path": rel_path,
            "size_bytes": st.st_size,
            "binary": True,
            "content": f"<binary file ({ext or 'unknown'}), {st.st_size:,} bytes>",
            "truncated": False,
        }
    raw = target.read_bytes()
    truncated = len(raw) > max_bytes
    text = scrub_text(raw[:max_bytes].decode("utf-8", errors="replace"))
    return {
        "rel_path": rel_path,
        "size_bytes": st.st_size,
        "binary": False,
        "content": text,
        "truncated": truncated,
    }
