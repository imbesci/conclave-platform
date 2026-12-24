"""Sandbox execution inspector and path-jailed workspace / Python cell browser."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .config import SANDBOX_DIR, safe_resolve_under, scrub_text
from .db import query_all, query_one


def list_sandboxes(status: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    where = ""
    params: list[Any] = []
    if status:
        where = "WHERE s.status = %s"
        params.append(status)
    params.append(max(1, min(limit, 300)))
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
        d = SANDBOX_DIR / r["sandbox_id"]
        r["has_workspace_dir"] = d.is_dir()
    return rows


def get_sandbox_detail(sandbox_id: str) -> dict[str, Any] | None:
    sbx = query_one("conclave_sandbox", "SELECT * FROM sandbox WHERE sandbox_id = %s", (sandbox_id,))
    if not sbx:
        return None
    events = query_all(
        "conclave_sandbox",
        "SELECT * FROM sandbox_event WHERE sandbox_id = %s ORDER BY at ASC",
        (sandbox_id,),
    )
    files = list_sandbox_files(sandbox_id)
    return {"sandbox": sbx, "events": events, "files": files}


def list_sandbox_files(sandbox_id: str) -> list[dict[str, Any]]:
    if not SANDBOX_DIR.exists():
        return []
    try:
        root = safe_resolve_under(SANDBOX_DIR, sandbox_id)
    except ValueError:
        return []
    if not root.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel = str(p.relative_to(root))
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
    root = safe_resolve_under(SANDBOX_DIR, sandbox_id)
    target: Path = safe_resolve_under(root, rel_path)
    if not target.is_file():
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
