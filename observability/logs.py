"""Log ingestion, structured parsing, fast historical search, and live SSE streaming."""

from __future__ import annotations

import asyncio
import json
import os
import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from .config import LOGS_DIR, SERVICE_BY_NAME, SERVICE_SPECS, scrub_text

# Regexes for parsing common Conclave service log formats
UVICORN_HTTP_RE = re.compile(
    r'^(?P<level>INFO|WARNING|ERROR|DEBUG|CRITICAL):\s+(?P<client>\S+)\s+-\s+"(?P<method>[A-Z]+)\s+(?P<path>[^\s"]+)\s+HTTP/[^"]+"\s+(?P<status>\d{3})'
)
HTTPX_REQ_RE = re.compile(
    r'^HTTP Request:\s+(?P<method>[A-Z]+)\s+(?P<url>\S+)\s+"HTTP/[^"]+\s+(?P<status>\d{3})'
)
PY_LOG_RE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?)\s+(?P<logger>\S+)\s+(?P<level>DEBUG|INFO|WARNING|WARN|ERROR|CRITICAL)\s+(?P<msg>.*)$"
)
NODE_LOG_RE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d+Z)\s+\[(?P<level>DEBUG|INFO|WARN|WARNING|ERROR)\]\s+(?P<msg>.*)$"
)
GENERIC_LEVEL_RE = re.compile(
    r"\b(Traceback|Exception|ERROR|CRITICAL|FATAL|WARN|WARNING)\b",
    re.IGNORECASE,
)
ENTITY_ID_RE = re.compile(
    r"\b(?P<id>(?:t|sp|ps|sbx|art|msg|apol|aud|out|wc|rel|pb|pbr|del|bnd)_[a-f0-9]{12,24})\b"
)
HEALTH_PATH_RE = re.compile(r'/(healthz|readyz)\b')


def list_log_files() -> list[dict[str, Any]]:
    known = [s.name for s in SERVICE_SPECS]
    found: dict[str, Path] = {}
    if LOGS_DIR.exists():
        for p in sorted(LOGS_DIR.glob("*.log")):
            found[p.stem] = p
    ordered_names = [n for n in known if n in found] + [n for n in sorted(found) if n not in known]
    result = []
    for name in ordered_names:
        p = found[name]
        st = p.stat()
        spec = SERVICE_BY_NAME.get(name)
        result.append(
            {
                "service": name,
                "plane": spec.plane if spec else "Platform",
                "path": str(p),
                "size_bytes": st.st_size,
                "mtime": st.st_mtime,
            }
        )
    return result


def parse_log_line(service: str, line_no: int, raw: str) -> dict[str, Any]:
    text = scrub_text(raw.rstrip("\r\n"))
    level = "INFO"
    ts: str | None = None
    http_status: int | None = None
    http_method: str | None = None
    http_path: str | None = None
    is_health = bool(HEALTH_PATH_RE.search(text))

    if m := UVICORN_HTTP_RE.match(text):
        level = m.group("level").upper()
        http_method = m.group("method")
        http_path = m.group("path")
        http_status = int(m.group("status"))
        if http_status >= 500:
            level = "ERROR"
        elif http_status >= 400:
            level = "WARN"
    elif m := HTTPX_REQ_RE.match(text):
        http_method = m.group("method")
        http_path = m.group("url")
        http_status = int(m.group("status"))
        if http_status >= 500:
            level = "ERROR"
        elif http_status >= 400:
            level = "WARN"
    elif (m := PY_LOG_RE.match(text)) or (m := NODE_LOG_RE.match(text)):
        ts = m.group("ts")
        lvl = m.group("level").upper()
        level = "WARN" if lvl == "WARNING" else lvl
    else:
        if m := GENERIC_LEVEL_RE.search(text):
            tok = m.group(1).upper()
            if tok in ("ERROR", "CRITICAL", "FATAL", "TRACEBACK", "EXCEPTION"):
                level = "ERROR"
            elif tok in ("WARN", "WARNING"):
                level = "WARN"
        elif text.startswith(("  File ", "    ", "}")):
            level = "DEBUG"

    entities = list(dict.fromkeys(m.group("id") for m in ENTITY_ID_RE.finditer(text)))[:8]
    return {
        "service": service,
        "line": line_no,
        "ts": ts,
        "level": level,
        "http_status": http_status,
        "http_method": http_method,
        "http_path": http_path,
        "is_health": is_health,
        "entities": entities,
        "raw": text,
    }


def _read_tail_bytes(path: Path, max_bytes: int) -> tuple[bytes, bool]:
    size = path.stat().st_size
    if size <= max_bytes:
        return path.read_bytes(), False
    with path.open("rb") as f:
        f.seek(size - max_bytes)
        data = f.read()
    # Drop partial first line
    nl = data.find(b"\n")
    if nl != -1:
        data = data[nl + 1 :]
    return data, True


def search_logs(
    services: list[str] | None = None,
    query: str = "",
    regex: bool = False,
    levels: list[str] | None = None,
    hide_health: bool = True,
    http_errors_only: bool = False,
    limit: int = 300,
    max_scan_mb: int = 12,
    context: int = 0,
) -> dict[str, Any]:
    """Fast reverse scan over one or many Conclave service logs."""
    limit = max(1, min(limit, 2000))
    context = max(0, min(context, 10))
    max_bytes = max(1, min(max_scan_mb, 64)) * 1024 * 1024

    avail = {f["service"]: Path(f["path"]) for f in list_log_files()}
    target_services = [s for s in (services or list(avail.keys())) if s in avail]
    level_set = {lv.upper() for lv in (levels or []) if lv.strip()}

    matcher = None
    if query:
        if regex:
            try:
                matcher = re.compile(query, re.IGNORECASE)
            except re.error as exc:
                raise ValueError(f"invalid regex: {exc}") from exc
        else:
            q_lower = query.lower()

    entries: list[dict[str, Any]] = []
    scanned_bytes = 0
    truncated_files: list[str] = []
    level_counts = {"ERROR": 0, "WARN": 0, "INFO": 0, "DEBUG": 0}

    per_file_cap = limit if len(target_services) == 1 else max(40, limit // max(1, len(target_services)) * 3)

    for svc in target_services:
        path = avail[svc]
        try:
            raw_bytes, was_trunc = _read_tail_bytes(path, max_bytes)
        except OSError:
            continue
        scanned_bytes += len(raw_bytes)
        if was_trunc:
            truncated_files.append(svc)
        lines = raw_bytes.decode("utf-8", errors="replace").splitlines()
        total_lines = len(lines)
        matched_indices: set[int] = set()
        file_hits = 0

        # Scan from newest to oldest
        for idx in range(total_lines - 1, -1, -1):
            raw = lines[idx]
            if not raw:
                continue
            if hide_health and HEALTH_PATH_RE.search(raw):
                continue
            if query:
                if matcher is not None:
                    if not matcher.search(raw):
                        continue
                elif q_lower not in raw.lower():
                    continue
            parsed = parse_log_line(svc, idx + 1, raw)
            if http_errors_only and not (parsed["http_status"] and parsed["http_status"] >= 400):
                continue
            if level_set and parsed["level"] not in level_set:
                continue
            matched_indices.add(idx)
            level_counts[parsed["level"]] = level_counts.get(parsed["level"], 0) + 1
            file_hits += 1
            if file_hits >= per_file_cap:
                break

        if context > 0 and matched_indices:
            expanded = set(matched_indices)
            for idx in list(matched_indices):
                for c in range(max(0, idx - context), min(total_lines, idx + context + 1)):
                    expanded.add(c)
            ordered = sorted(expanded)
            for idx in ordered:
                parsed = parse_log_line(svc, idx + 1, lines[idx])
                parsed["is_context"] = idx not in matched_indices
                entries.append(parsed)
        else:
            for idx in sorted(matched_indices):
                parsed = parse_log_line(svc, idx + 1, lines[idx])
                parsed["is_context"] = False
                entries.append(parsed)

    # Sort multi-service results cleanly (by timestamp if present, else preserve newest-at-bottom order)
    if len(target_services) > 1:
        entries = entries[-limit:]
    else:
        entries = entries[-limit:]

    return {
        "services": target_services,
        "count": len(entries),
        "scanned_bytes": scanned_bytes,
        "truncated_files": truncated_files,
        "level_counts": level_counts,
        "entries": entries,
    }


def recent_error_summary(max_per_service: int = 8) -> dict[str, Any]:
    """Quick scan of recent WARN/ERROR/HTTP 4xx-5xx lines across all services for the overview dashboard."""
    avail = {f["service"]: Path(f["path"]) for f in list_log_files()}
    by_service: dict[str, dict[str, int]] = {}
    recent: list[dict[str, Any]] = []
    for svc, path in avail.items():
        try:
            raw_bytes, _ = _read_tail_bytes(path, 512 * 1024)
        except OSError:
            continue
        lines = raw_bytes.decode("utf-8", errors="replace").splitlines()
        errs = 0
        warns = 0
        picked = 0
        for idx in range(len(lines) - 1, -1, -1):
            raw = lines[idx]
            if not raw or HEALTH_PATH_RE.search(raw):
                continue
            parsed = parse_log_line(svc, idx + 1, raw)
            if parsed["level"] == "ERROR":
                errs += 1
                if picked < max_per_service:
                    recent.append(parsed)
                    picked += 1
            elif parsed["level"] == "WARN":
                warns += 1
                if picked < max_per_service // 2:
                    recent.append(parsed)
                    picked += 1
        by_service[svc] = {"errors": errs, "warns": warns}
    return {"by_service": by_service, "recent": recent[:40]}


async def stream_logs_sse(
    services: list[str] | None = None,
    query: str = "",
    hide_health: bool = True,
    initial_lines: int = 80,
) -> AsyncIterator[str]:
    """Live SSE generator that tails one or more Conclave service log files in real time."""
    avail = {f["service"]: Path(f["path"]) for f in list_log_files()}
    target = [s for s in (services or list(avail.keys())) if s in avail]
    q_lower = query.lower().strip()

    # Track byte offsets and approximate line counts per file
    offsets: dict[str, int] = {}
    line_nos: dict[str, int] = {}

    # Send initial backlog
    backlog: list[dict[str, Any]] = []
    per_svc_init = max(10, initial_lines // max(1, len(target)))
    for svc in target:
        path = avail[svc]
        try:
            size = path.stat().st_size
            offsets[svc] = size
            chunk, _ = _read_tail_bytes(path, 128 * 1024)
            lines = chunk.decode("utf-8", errors="replace").splitlines()
            line_nos[svc] = len(lines)
            picked = []
            for idx in range(len(lines) - 1, -1, -1):
                raw = lines[idx]
                if not raw:
                    continue
                if hide_health and HEALTH_PATH_RE.search(raw):
                    continue
                if q_lower and q_lower not in raw.lower():
                    continue
                picked.append(parse_log_line(svc, idx + 1, raw))
                if len(picked) >= per_svc_init:
                    break
            backlog.extend(reversed(picked))
        except OSError:
            offsets[svc] = 0
            line_nos[svc] = 0

    yield f"event: init\ndata: {json.dumps({'services': target, 'entries': backlog[-initial_lines:]})}\n\n"

    heartbeat = 0
    while True:
        await asyncio.sleep(0.4)
        new_entries: list[dict[str, Any]] = []
        for svc in target:
            path = avail[svc]
            try:
                st = os.stat(path)
            except OSError:
                continue
            prev = offsets.get(svc, 0)
            if st.st_size < prev:
                # Log file rotated/truncated
                prev = 0
            if st.st_size > prev:
                try:
                    with path.open("rb") as f:
                        f.seek(prev)
                        chunk = f.read(min(st.st_size - prev, 512 * 1024))
                    offsets[svc] = prev + len(chunk)
                    for raw in chunk.decode("utf-8", errors="replace").splitlines():
                        line_nos[svc] = line_nos.get(svc, 0) + 1
                        if not raw:
                            continue
                        if hide_health and HEALTH_PATH_RE.search(raw):
                            continue
                        if q_lower and q_lower not in raw.lower():
                            continue
                        new_entries.append(parse_log_line(svc, line_nos[svc], raw))
                except OSError:
                    continue

        if new_entries:
            yield f"event: lines\ndata: {json.dumps(new_entries)}\n\n"
            heartbeat = 0
        else:
            heartbeat += 1
            if heartbeat >= 25:
                yield ": keepalive\n\n"
                heartbeat = 0
