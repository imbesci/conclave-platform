from __future__ import annotations

from pathlib import Path


def safe_resolve_under(base: Path, rel: str) -> Path:
    base_resolved = base.resolve()
    target = (base_resolved / rel.lstrip("/")).resolve()
    if not target.is_relative_to(base_resolved):
        raise ValueError("path escapes allowed root")
    return target
