from __future__ import annotations

import json
import os
import subprocess
import sys
import time

from local_stack.environment import env
from local_stack.health import healthy
from local_stack.services import SERVICES
from local_stack.settings import LOGS, PIDS, ROOT


def pids() -> dict[str, int]:
    return json.loads(PIDS.read_text()) if PIDS.exists() else {}


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def start(name: str) -> None:
    _, repo, cmd, extra, _ = next(s for s in SERVICES if s[0] == name)
    current = pids()
    if name in current and alive(current[name]):
        return
    LOGS.mkdir(parents=True, exist_ok=True)
    log = (LOGS / f"{name}.log").open("ab")
    proc = subprocess.Popen(
        cmd, cwd=ROOT / repo, env=env(extra), stdout=log, stderr=subprocess.STDOUT, start_new_session=True
    )
    current[name] = proc.pid
    PIDS.write_text(json.dumps(current, indent=2))


def wait(names: list[str], timeout: float = 120) -> None:
    deadline = time.time() + timeout
    for name in names:
        check = next(s for s in SERVICES if s[0] == name)[4]
        while not healthy(check):
            if not alive(pids().get(name, 0)):
                sys.exit(f"{name} exited; see {LOGS / (name + '.log')}")
            if time.time() > deadline:
                sys.exit(f"{name} did not become healthy; see {LOGS / (name + '.log')}")
            time.sleep(0.5)
        print(f"  ✓ {name}")
