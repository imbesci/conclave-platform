#!/usr/bin/env python3
"""Run the whole of Conclave on one machine, as plain processes. Standard library only.

    python local/stack.py up        # migrate, start everything, wait until healthy; the first time also seed
    python local/stack.py up --e2e  # the same, and let `make e2e` run against it
    python local/stack.py seed      # put the demo firm back as it was; undoes what admins changed
    python local/stack.py status
    python local/stack.py down
    python local/stack.py logs edge

Needs: Postgres 16 with pgvector on CONCLAVE_PG (default postgresql://postgres@localhost:5432, trust auth), the
`temporal` CLI, uv, Node 22 (22.18 or later) with pnpm, and the six repos side by side. `docker compose up postgres` starts a
suitable Postgres if you don't have one. State, logs and files go in conclave-platform/.conclave/.
"""

from __future__ import annotations

import sys

from local_stack.dashboard import obs_ui_down, obs_ui_status, obs_ui_up
from local_stack.monitoring import obs_down, obs_status, obs_up
from local_stack.observer_login import observer
from local_stack.seeding import seed
from local_stack.settings import LOGS
from local_stack.status import status
from local_stack.whole_stack import down, up


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "up":
        up(for_tests="--e2e" in sys.argv)
    elif cmd == "seed":
        seed()
    elif cmd == "down":
        down()
    elif cmd == "obs-up":
        obs_up()
    elif cmd == "obs-down":
        obs_down()
    elif cmd == "obs-status":
        obs_status()
    elif cmd == "obs-ui-up":
        obs_ui_up()
    elif cmd == "obs-ui-down":
        obs_ui_down()
    elif cmd == "obs-ui-status":
        obs_ui_status()
    elif cmd == "observer":
        print(observer())
    elif cmd == "logs":
        print((LOGS / f"{sys.argv[2]}.log").read_text()[-20000:])
    else:
        status()


if __name__ == "__main__":
    main()
