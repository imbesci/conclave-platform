from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from observability.databases import query_all
from observability.safe_paths import safe_resolve_under
from observability.scrubbing import scrub_text
from observability.settings import SANDBOX_DIR

_SANDBOX_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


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
