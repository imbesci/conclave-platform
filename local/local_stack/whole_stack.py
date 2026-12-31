from __future__ import annotations

import os
import signal
import sys

from local_stack.database import createdb
from local_stack.environment import run
from local_stack.node import need_node
from local_stack.observer_login import observer
from local_stack.processes import alive, pids, start, wait
from local_stack.seeding import needs_seed, seed
from local_stack.services import STAGES
from local_stack.settings import E2E_OK, EDGE_URL, PG, PIDS, ROOT, STATE


def up(for_tests: bool = False) -> None:
    need_node()
    STATE.mkdir(exist_ok=True)
    new_token = not os.environ.get("CONCLAVE_SERVICE_TOKEN") and not (STATE / "service-token").exists()
    if new_token and any(alive(pid) for pid in pids().values()):
        sys.exit(
            "The running services still use the old shared token. Run `make down` first, then `make up`."
        )
    E2E_OK.unlink(missing_ok=True)
    if for_tests:
        E2E_OK.write_text(EDGE_URL)
    print("databases and migrations")
    for db in ["conclave_app", "conclave_agents", "conclave_sandbox"]:
        createdb(db)
    observer()
    run("conclave-core", ["uv", "run", "--no-sync", "conclave-db", "migrate"])
    run(
        "conclave-sandbox",
        [
            "uv",
            "run",
            "--no-sync",
            "conclave-store-migrate",
            "sandbox_mcp",
            "--url",
            f"{PG}/conclave_sandbox",
        ],
    )
    for module, db in [
        ("store1_mcp", "conclave_store1"),
        ("docs_mcp", "conclave_docs"),
        ("actions_mcp", "conclave_actions"),
    ]:
        run(
            "conclave-data",
            [
                "uv",
                "run",
                "--no-sync",
                "conclave-store-migrate",
                module,
                "--create-db",
                "--url",
                f"{PG}/{db}",
            ],
        )
    web = ROOT / "conclave-edge" / "web"
    dist_index = web / "dist" / "browser" / "index.html"
    src_mtime = max(
        (p.stat().st_mtime for p in (web / "src").rglob("*") if p.is_file()),
        default=0.0,
    )
    pkg_mtime = (web / "package.json").stat().st_mtime if (web / "package.json").exists() else 0.0
    needs_build = not dist_index.exists() or dist_index.stat().st_mtime < max(src_mtime, pkg_mtime)
    if needs_build:
        print("building the web app")
        if not (web / "node_modules").exists():
            run("conclave-edge/web", ["pnpm", "install", "--frozen-lockfile"])
        run("conclave-edge/web", ["pnpm", "build"])
    for i, stage in enumerate(STAGES):
        print(f"stage {i + 1}: {', '.join(stage)}")
        for name in stage:
            start(name)
        wait(stage)
        if i == 0 and needs_seed():
            seed()
    print(f"\nConclave is up: {EDGE_URL}  (Temporal UI: http://localhost:8233)")


def down() -> None:
    E2E_OK.unlink(missing_ok=True)
    for name, pid in reversed(list(pids().items())):
        if alive(pid):
            try:
                os.killpg(pid, signal.SIGTERM)
            except OSError:
                pass
            print(f"  stopped {name}")
    PIDS.unlink(missing_ok=True)
