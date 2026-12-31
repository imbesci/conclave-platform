from __future__ import annotations

from local_stack.database import psql
from local_stack.environment import run
from local_stack.settings import SEEDING


def seed() -> None:
    print("seeding the demo firm")
    SEEDING.touch()
    run("conclave-data", ["uv", "run", "--no-sync", "conclave-seed"])
    SEEDING.unlink()


def needs_seed() -> bool:
    """Only an empty or half-seeded stack: seeding again would undo what admins changed since."""
    return SEEDING.exists() or not psql(
        "conclave_app", "select 1 from principal where not is_service limit 1"
    )
