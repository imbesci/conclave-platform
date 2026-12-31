from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import socket
import struct
import urllib.parse
from pathlib import Path


def _find_chrome() -> str | None:
    candidates = [
        os.environ.get("CONCLAVE_CHROME_BIN"),
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        shutil.which("google-chrome"),
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
    ]
    pw_cache = Path.home() / "Library" / "Caches" / "ms-playwright"
    if pw_cache.is_dir():
        for p in sorted(pw_cache.glob("chromium_headless_shell-*/**/chrome-headless-shell"), reverse=True):
            candidates.append(str(p))
        for p in sorted(pw_cache.glob("chromium-*/**/Chromium"), reverse=True):
            candidates.append(str(p))
    for c in candidates:
        if c and Path(c).is_file():
            return c
    return None


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _CDP:
    """Minimal stdlib RFC6455 Chrome DevTools Protocol client (zero external dependencies)."""

    def __init__(self, ws_url: str) -> None:
        self.ws_url = ws_url
        self.sock: socket.socket | None = None
        self.seq = 0
        self.console_errors: list[str] = []
        self.exceptions: list[str] = []
        self.failed_urls: list[tuple[int, str]] = []

    def __enter__(self):
        parsed = urllib.parse.urlparse(self.ws_url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 80
        path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
        self.sock = socket.create_connection((host, port), timeout=15)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode("ascii"))
        hdr = b""
        while b"\r\n\r\n" not in hdr:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise RuntimeError("WebSocket handshake failed")
            hdr += chunk
        expect = base64.b64encode(
            hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
        ).decode()
        if expect.encode() not in hdr:
            raise RuntimeError(f"Invalid WebSocket accept header: {hdr[:200]!r}")
        self._buf = bytearray(hdr.split(b"\r\n\r\n", 1)[1])
        self.call("Runtime.enable")
        self.call("Page.enable")
        self.call("Network.enable")
        return self

    def __exit__(self, *_):
        if self.sock:
            self.sock.close()

    def _recv_exact(self, n: int) -> bytes:
        assert self.sock is not None
        while len(self._buf) < n:
            chunk = self.sock.recv(65_536)
            if not chunk:
                raise RuntimeError("CDP socket closed")
            self._buf.extend(chunk)
        out = bytes(self._buf[:n])
        del self._buf[:n]
        return out

    def _send_text(self, text: str) -> None:
        assert self.sock is not None
        data = text.encode("utf-8")
        mask = os.urandom(4)
        header = bytearray([0x81])
        ln = len(data)
        if ln < 126:
            header.append(0x80 | ln)
        elif ln < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", ln))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", ln))
        header.extend(mask)
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(data))
        self.sock.sendall(bytes(header) + masked)

    def _recv_msg(self) -> dict:
        while True:
            b1, b2 = self._recv_exact(2)
            opcode = b1 & 0x0F
            ln = b2 & 0x7F
            if ln == 126:
                ln = struct.unpack("!H", self._recv_exact(2))[0]
            elif ln == 127:
                ln = struct.unpack("!Q", self._recv_exact(8))[0]
            payload = self._recv_exact(ln)
            if opcode == 0x8:
                raise RuntimeError("CDP connection closed")
            if opcode == 0x9:
                assert self.sock is not None
                self.sock.sendall(bytes([0x8A, 0x80, 0, 0, 0, 0]))
                continue
            if opcode == 0x1:
                return json.loads(payload.decode("utf-8"))

    def call(self, method: str, params: dict | None = None) -> dict:
        self.seq += 1
        cid = self.seq
        self._send_text(json.dumps({"id": cid, "method": method, "params": params or {}}))
        while True:
            msg = self._recv_msg()
            if msg.get("id") == cid:
                if "error" in msg:
                    raise RuntimeError(f"CDP {method} failed: {msg['error']}")
                return msg.get("result", {})
            if msg.get("method") == "Runtime.exceptionThrown":
                desc = msg["params"]["exceptionDetails"].get("exception", {}).get("description") or msg[
                    "params"
                ]["exceptionDetails"].get("text", "")
                self.exceptions.append(str(desc))
            elif msg.get("method") == "Runtime.consoleAPICalled" and msg["params"].get("type") == "error":
                txt = " ".join(
                    str(a.get("value") or a.get("description") or "") for a in msg["params"].get("args", [])
                )
                self.console_errors.append(txt)
            elif msg.get("method") == "Network.responseReceived":
                resp = msg["params"].get("response", {})
                st = int(resp.get("status", 200))
                if st >= 400:
                    self.failed_urls.append((st, str(resp.get("url", ""))))

    def eval(self, expr: str):
        r = self.call("Runtime.evaluate", {"expression": expr, "awaitPromise": True, "returnByValue": True})
        if "exceptionDetails" in r:
            raise RuntimeError(f"JS eval error: {r['exceptionDetails']}")
        return r.get("result", {}).get("value")
