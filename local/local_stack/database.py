from __future__ import annotations

import shutil
import subprocess
import sys

from local_stack.settings import PG


def psql(db: str, sql: str) -> str:
    if not shutil.which("psql"):
        sys.exit("psql is needed to set up the databases")
    cmd = ["psql", f"{PG}/{db}", "-XAtq", "-v", "ON_ERROR_STOP=1", "-c", sql]
    return subprocess.run(cmd, stdout=subprocess.PIPE, text=True, check=True).stdout.strip()


def createdb(name: str) -> None:
    if not psql("postgres", f"select 1 from pg_database where datname = '{name}'"):
        psql("postgres", f'create database "{name}"')
