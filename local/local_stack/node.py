from __future__ import annotations

import functools
import os
import shutil
import subprocess
import sys
from pathlib import Path

NODE_MAJOR, NODE_MINOR = 22, 18


NODE_HOMES = ("/opt/homebrew/opt", "/usr/local/opt")


def node_version(node: str) -> tuple[int, ...]:
    try:
        out = subprocess.run(
            [node, "--version"], check=False, stdout=subprocess.PIPE, text=True, timeout=10
        ).stdout
        return tuple(int(n) for n in out.strip().lstrip("v").split("."))
    except (OSError, ValueError, subprocess.SubprocessError):
        return ()


@functools.cache
def node_bin() -> str | None:
    """The Node to run the agents with: CONCLAVE_NODE, the one on PATH, or Homebrew's node@22, if it is a Node 22."""
    places = [
        os.environ.get("CONCLAVE_NODE"),
        shutil.which("node"),
        *(f"{home}/node@{NODE_MAJOR}/bin/node" for home in NODE_HOMES),
    ]
    for node in places:
        version = node_version(node) if node and Path(node).exists() else ()
        if version[:1] == (NODE_MAJOR,) and version >= (NODE_MAJOR, NODE_MINOR):
            return node
    return None


def need_node() -> None:
    if not node_bin():
        have = ".".join(map(str, node_version(shutil.which("node") or "node"))) or "none"
        sys.exit(
            f"Conclave's agents run on Node {NODE_MAJOR} ({NODE_MAJOR}.{NODE_MINOR} or later), as on AWS; `node` here is {have}. "
            f"Install it (`brew install node@{NODE_MAJOR}`) or set CONCLAVE_NODE to its path."
        )
