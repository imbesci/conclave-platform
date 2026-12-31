"""The database part of scripts/bootstrap-rds-secrets.sh, against a real Postgres (CONCLAVE_TEST_PG)."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "db-bootstrap.sh"
PG = os.environ.get("CONCLAVE_TEST_PG", "").rstrip("/")
ADMIN = "bootstrap_admin"
DATABASES = ["conclave_agents", "temporal", "temporal_visibility"]
ROLES = ["temporal", "conclave_agents", ADMIN]

pytestmark = pytest.mark.skipif(not PG or not shutil.which("psql"), reason="needs psql and CONCLAVE_TEST_PG")


def psql(url: str, sql: str) -> str:
    done = subprocess.run(
        ["psql", url, "-XAtq", "-v", "ON_ERROR_STOP=1", "-c", sql],
        check=False,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def as_role(role: str) -> str:
    return f"postgresql://{role}@{PG.rpartition('@')[2].removeprefix('postgresql://')}"


@pytest.fixture
def admin():
    """An admin like the RDS master user: may create roles and databases, but is no superuser."""

    in_use = psql(
        f"{PG}/postgres",
        f"""
        select datname from pg_database where datname in ({", ".join(f"'{n}'" for n in DATABASES)})
        union select rolname from pg_roles where rolname in ({", ".join(f"'{n}'" for n in ROLES)})""",
    )
    if in_use:
        pytest.skip(f"this Postgres already has {in_use.split()}; not touching them")
    psql(f"{PG}/postgres", f"create role {ADMIN} login createdb createrole")
    yield as_role(ADMIN)
    for name in DATABASES:
        psql(f"{PG}/postgres", f"drop database if exists {name} with (force)")
    for role in ROLES:
        psql(f"{PG}/postgres", f"drop role if exists {role}")


def bootstrap(admin: str, password: str) -> None:
    env = {**os.environ, "APP_URL": admin, "TEMPORAL_URL": admin, "TEMPORAL_PASSWORD": password}
    done = subprocess.run(["sh", str(SCRIPT)], check=False, env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def password_hash() -> str:
    return psql(f"{PG}/postgres", "select rolpassword from pg_authid where rolname = 'temporal'")


def test_temporal_gets_its_own_login_and_databases(admin):
    bootstrap(admin, "first")
    owners = psql(
        f"{PG}/postgres",
        "select string_agg(datname || '=' || pg_get_userbyid(datdba), ',' order by datname)"
        " from pg_database where datname like 'temporal%'",
    )
    assert owners == "temporal=temporal,temporal_visibility=temporal"
    flags = psql(
        f"{PG}/postgres",
        "select rolcanlogin, rolsuper, rolcreaterole, rolcreatedb from pg_roles where rolname = 'temporal'",
    )
    assert flags == "t|f|f|f"
    before = password_hash()
    psql(f"{as_role('temporal')}/temporal", "create table made_by_schema_job (id int)")

    bootstrap(admin, "second")
    assert password_hash() != before, "running it again sets the password it was given"


def test_an_older_install_hands_its_tables_to_temporal(admin):
    for name in ["temporal", "temporal_visibility"]:
        psql(f"{admin}/postgres", f"create database {name}")
        psql(f"{admin}/{name}", "create table executions (id serial primary key); create view v as select 1")
        psql(f"{admin}/{name}", "create function f(int) returns int language sql as 'select 1'")
    bootstrap(admin, "pw")
    for name in ["temporal", "temporal_visibility"]:
        psql(
            f"{as_role('temporal')}/{name}",
            "alter table executions add column extra int; insert into executions default values",
        )
        psql(
            f"{as_role('temporal')}/{name}",
            "create or replace function f(int) returns int language sql as 'select 2'",
        )
