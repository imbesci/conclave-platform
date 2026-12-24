"""Live process monitor, health prober, disk usage, and Tailscale status."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import socket
import subprocess
import time
import urllib.request
from pathlib import Path
from typing import Any

from .config import (
    ARTIFACTS_DIR,
    AUDIT_DIR,
    HARNESS_DIR,
    LOGS_DIR,
    PIDS_FILE,
    SANDBOX_DIR,
    SERVICE_SPECS,
    STATE_DIR,
)


def _read_pids() -> dict[str, int]:
    if not PIDS_FILE.is_file():
        return {}
    try:
        return json.loads(PIDS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _ps_table() -> dict[int, dict[str, Any]]:
    """Snapshot all user processes (pid, ppid, %cpu, rss KB, etime, args) in one fast ps call."""
    out: dict[int, dict[str, Any]] = {}
    try:
        proc = subprocess.run(
            ["ps", "-axo", "pid=,ppid=,pcpu=,rss=,etime=,command="],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        for ln in proc.stdout.splitlines():
            parts = ln.strip().split(None, 5)
            if len(parts) < 6:
                continue
            try:
                pid = int(parts[0])
                ppid = int(parts[1])
                cpu = float(parts[2])
                rss_kb = int(parts[3])
            except ValueError:
                continue
            out[pid] = {
                "pid": pid,
                "ppid": ppid,
                "cpu_pct": cpu,
                "rss_mb": round(rss_kb / 1024.0, 1),
                "elapsed": parts[4],
                "command": parts[5],
            }
    except (OSError, subprocess.SubprocessError):
        return out
    return out


def _aggregate_proc_tree(root_pid: int, table: dict[int, dict[str, Any]]) -> dict[str, Any] | None:
    if root_pid not in table:
        return None
    # Collect root + direct/indirect children (e.g. uv run -> python uvicorn)
    pids = [root_pid]
    seen = {root_pid}
    idx = 0
    while idx < len(pids):
        cur = pids[idx]
        idx += 1
        for p, info in table.items():
            if info["ppid"] == cur and p not in seen:
                seen.add(p)
                pids.append(p)
    cpu = round(sum(table[p]["cpu_pct"] for p in pids), 1)
    rss_mb = round(sum(table[p]["rss_mb"] for p in pids), 1)
    leaf = table[pids[-1]]
    return {
        "pid": root_pid,
        "child_pids": pids[1:],
        "cpu_pct": cpu,
        "rss_mb": rss_mb,
        "elapsed": table[root_pid]["elapsed"],
        "command": leaf["command"][:240],
    }


def _probe_sync(health_url: str | None) -> tuple[bool, float | None, str | None]:
    if not health_url:
        return True, None, None
    t0 = time.perf_counter()
    try:
        if health_url.startswith("tcp:"):
            port = int(health_url.split(":", 1)[1])
            with socket.create_connection(("127.0.0.1", port), timeout=1.5):
                return True, round((time.perf_counter() - t0) * 1000, 1), None
        with urllib.request.urlopen(health_url, timeout=1.5) as resp:
            ok = resp.status == 200
            return ok, round((time.perf_counter() - t0) * 1000, 1), None if ok else f"HTTP {resp.status}"
    except (OSError, ValueError) as exc:
        return False, round((time.perf_counter() - t0) * 1000, 1), str(exc)[:120]


async def get_services_health() -> list[dict[str, Any]]:
    pids = _read_pids()
    ps_map = _ps_table()

    async def probe_one(spec) -> dict[str, Any]:
        pid = pids.get(spec.name)
        proc_info = _aggregate_proc_tree(pid, ps_map) if pid else None
        alive = proc_info is not None
        if not alive and pid:
            try:
                os.kill(pid, 0)
                alive = True
            except OSError:
                alive = False
        ok, latency_ms, err = await asyncio.to_thread(_probe_sync, spec.health_url)
        # If process is alive and has no HTTP health URL (e.g. relay), healthy = alive
        if spec.health_url is None:
            status = "healthy" if alive else "stopped"
        elif ok:
            status = "healthy"
        elif alive:
            status = "degraded"
        else:
            status = "stopped"
        log_path = LOGS_DIR / f"{spec.name}.log"
        log_bytes = log_path.stat().st_size if log_path.is_file() else 0
        return {
            "name": spec.name,
            "plane": spec.plane,
            "repo": spec.repo,
            "port": spec.port,
            "description": spec.description,
            "status": status,
            "alive": alive,
            "health_ok": ok,
            "latency_ms": latency_ms,
            "health_error": err,
            "pid": pid,
            "cpu_pct": proc_info["cpu_pct"] if proc_info else 0.0,
            "rss_mb": proc_info["rss_mb"] if proc_info else 0.0,
            "elapsed": proc_info["elapsed"] if proc_info else None,
            "command": proc_info["command"] if proc_info else None,
            "log_bytes": log_bytes,
        }

    return list(await asyncio.gather(*(probe_one(s) for s in SERVICE_SPECS)))


def _dir_size(path: Path) -> tuple[int, int]:
    if not path.exists():
        return 0, 0
    total = 0
    files = 0
    for root, _, fnames in os.walk(path):
        for fn in fnames:
            files += 1
            try:
                total += os.path.getsize(os.path.join(root, fn))
            except OSError:
                pass
    return total, files


def get_storage_usage() -> list[dict[str, Any]]:
    targets = [
        ("logs", LOGS_DIR),
        ("harness", HARNESS_DIR),
        ("audit", AUDIT_DIR),
        ("sandboxes", SANDBOX_DIR),
        ("artifacts", ARTIFACTS_DIR),
    ]
    out = []
    for label, p in targets:
        b, n = _dir_size(p)
        out.append({"name": label, "path": str(p), "size_bytes": b, "file_count": n})
    for single in ("temporal.db", "mailbox.jsonl"):
        f = STATE_DIR / single
        out.append(
            {
                "name": single,
                "path": str(f),
                "size_bytes": f.stat().st_size if f.is_file() else 0,
                "file_count": 1 if f.is_file() else 0,
            }
        )
    return out


def get_tailscale_status() -> dict[str, Any]:
    ts = shutil.which("tailscale")
    if not ts:
        return {"available": False}
    try:
        st_p = subprocess.run([ts, "status", "--json"], capture_output=True, text=True, timeout=3, check=False)
        sv_p = subprocess.run([ts, "serve", "status"], capture_output=True, text=True, timeout=3, check=False)
        self_info = {}
        if st_p.returncode == 0 and st_p.stdout.strip():
            data = json.loads(st_p.stdout)
            me = data.get("Self") or {}
            self_info = {
                "dns_name": (me.get("DNSName") or "").rstrip("."),
                "host_name": me.get("HostName"),
                "tailscale_ips": me.get("TailscaleIPs") or [],
                "online": me.get("Online"),
            }
        return {
            "available": True,
            "self": self_info,
            "serve_status": sv_p.stdout.strip() if sv_p.returncode == 0 else "",
        }
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
        return {"available": False, "error": str(exc)}
