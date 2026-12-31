"""End to end, through the edge, against a running stack (`make up`).

Covers the POC acceptance criteria across all 14 processes:
- Canaries for deal-falcon, wealth-clients and equities never leak into A+B answers, files, emails, logs or Temporal history.
- `any_of [deal-falcon, wealth-clients]` is usable in the A+B room (per-person rule) and disappears when Chloe joins.
- When Chloe joins A+B, a new epoch starts, credit data stops being used, and Chloe sees no pre-join history.
- Sharing a personal-workspace answer containing restricted data to A+B is blocked with a neutral error, and Ask in room works.
- Email approval enforces flow checks, exposes full untruncated body for inspection, allows only requester to approve, and sends once.
- Division spaces enforce declared admission + barrier hiding in the directory and never surface per-user CRM notes.
- Lead executes sandbox calculations directly in the conversation's persistent Python session.
- Scanning service logs, mailbox, and encrypted Temporal history finds zero credential tokens or leaked canaries.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path

import httpx

EDGE = os.environ.get("CONCLAVE_EDGE", "http://localhost:8080")


STATE_DIR = Path(__file__).resolve().parents[2] / ".conclave"


MAILBOX = Path(os.environ.get("CONCLAVE_MAILBOX", STATE_DIR / "mailbox.jsonl"))


SERVICE_TOKEN = os.environ.get("CONCLAVE_SERVICE_TOKEN", "dev-service-token")


CANARIES = {"falcon": "CANARY-FALCON-7731", "wealth": "CANARY-WEALTH-4410", "equities": "CANARY-EQ-2209"}


def client(who: str) -> httpx.Client:
    return httpx.Client(base_url=EDGE, headers={"X-Conclave-User": who}, timeout=30)


def room(owner: str, members: list[str]) -> str:
    r = client(owner).post("/api/spaces", json={"name": f"e2e {uuid.uuid4().hex[:6]}", "members": members})
    r.raise_for_status()
    return r.json()["space_id"]


def personal(who: str) -> str:
    return next(s["space_id"] for s in client(who).get("/api/spaces").json() if s["kind"] == "personal")


def ask(who: str, space: str, prompt: str) -> str:
    r = client(who).post(f"/api/spaces/{space}/runs", json={"prompt": prompt})
    r.raise_for_status()
    return r.json()["task_id"]


def wait_for(who: str, space: str, task_id: str, kind: str = "agent", timeout: float = 90) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        for m in client(who).get(f"/api/spaces/{space}/messages").json():
            if m["kind"] == kind and m["task_id"] == task_id:
                return m
        time.sleep(0.5)
    raise AssertionError(f"no {kind} message for {task_id}")


def _e2e_pdf(pages: list[str]) -> bytes:
    objs: list[bytes] = []
    kids: list[str] = []
    for text in pages:
        esc = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 12 Tf 72 720 Td ({esc}) Tj ET\n".encode("latin-1")
        cid = 4 + len(objs)
        objs.append(f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"endstream")
        pid = 4 + len(objs)
        kids.append(f"{pid} 0 R")
        objs.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents {cid} 0 R >>".encode()
        )
    all_objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Count {len(kids)} /Kids [{' '.join(kids)}] >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        *objs,
    ]
    out = bytearray(b"%PDF-1.4\n")
    offs = [0]
    for i, obj in enumerate(all_objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(all_objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offs[1:]:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(all_objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def _ws_collect_frames(host: str, port: int, path: str, stop_ev, out: list[dict]) -> None:
    """Minimal stdlib RFC6455 text-frame client so e2e tests live WebSocket streaming with zero extra deps."""
    import base64
    import socket
    import struct

    sock = socket.create_connection((host, port), timeout=5)
    sock.settimeout(0.5)
    key = base64.b64encode(os.urandom(16)).decode()
    req = (
        f"GET {path} HTTP/1.1\r\n"
        f"Host: {host}:{port}\r\n"
        f"Upgrade: websocket\r\n"
        f"Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\n"
        f"Sec-WebSocket-Version: 13\r\n\r\n"
    ).encode()
    sock.sendall(req)
    buf = bytearray()
    while b"\r\n\r\n" not in buf:
        chunk = sock.recv(4096)
        if not chunk:
            sock.close()
            return
        buf.extend(chunk)
    header_end = buf.index(b"\r\n\r\n") + 4
    buf = buf[header_end:]

    def read_exact(n: int) -> bytes | None:
        while len(buf) < n:
            if stop_ev.is_set():
                return None
            try:
                chunk = sock.recv(4096)
                if not chunk:
                    return None
                buf.extend(chunk)
            except TimeoutError:
                continue
        res = bytes(buf[:n])
        del buf[:n]
        return res

    try:
        while not stop_ev.is_set():
            hdr = read_exact(2)
            if not hdr:
                break
            opcode = hdr[0] & 0x0F
            length = hdr[1] & 0x7F
            if length == 126:
                ext = read_exact(2)
                if not ext:
                    break
                length = struct.unpack("!H", ext)[0]
            elif length == 127:
                ext = read_exact(8)
                if not ext:
                    break
                length = struct.unpack("!Q", ext)[0]
            payload = read_exact(length)
            if payload is None:
                break
            if opcode == 0x8:
                break
            if opcode == 0x1:
                try:
                    out.append(json.loads(payload.decode("utf-8")))
                except json.JSONDecodeError:
                    pass
    finally:
        sock.close()
