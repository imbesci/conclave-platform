from __future__ import annotations

from local_stack.dashboard import obs_ui_status
from local_stack.health import healthy
from local_stack.monitoring import obs_status
from local_stack.processes import alive, pids
from local_stack.services import SERVICES


def status() -> None:
    for name, *_rest, check in SERVICES:
        pid = pids().get(name)
        state = (
            "healthy"
            if pid and alive(pid) and healthy(check)
            else ("running" if pid and alive(pid) else "stopped")
        )
        print(f"  {name:14} {state}")
    obs_status()
    obs_ui_status()
