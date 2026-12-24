"""Who can open the Observatory, and what its SQL box can do."""

from __future__ import annotations

import os
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from observability import db, guard, server

PG = os.environ.get("CONCLAVE_TEST_PG", "").rstrip("/")


@pytest.fixture
def configure(monkeypatch):
    def set_up(host: str = "127.0.0.1", token: str = "", allowed: str = "") -> None:
        monkeypatch.setenv("CONCLAVE_OBS_TOKEN", token)
        monkeypatch.setenv("CONCLAVE_OBS_ALLOWED_HOSTS", allowed)
        guard.configure(host)

    yield set_up
    monkeypatch.undo()
    guard.configure("127.0.0.1")


def test_another_sites_name_for_this_address_is_refused(configure):
    configure()
    client = TestClient(server.app)
    assert client.get("/api/services", headers={"host": "rebind.example.net:8090"}).status_code == 400
    assert client.get("/healthz", headers={"host": "localhost:8090"}).status_code == 200
    assert client.get("/", headers={"host": "[::1]:8090"}).status_code == 200


@pytest.mark.parametrize("settings", [{"host": "0.0.0.0"}, {"allowed": "box.example.net"}])
def test_opening_it_to_others_needs_a_token(configure, settings):
    with pytest.raises(SystemExit):
        configure(**settings)
    configure(**settings, token="right")


def test_with_a_token_every_page_asks_for_it(configure):
    configure(token="right", allowed="box.example.net")
    client = TestClient(server.app, base_url="http://box.example.net", follow_redirects=False)
    assert client.get("/healthz").status_code == 200
    for path in ["/", "/api/db/overview", "/static/app.js", "/api/openapi.json"]:
        assert client.get(path).status_code == 401, path
    assert client.post("/v1/traces", content=b"{}").status_code == 401
    assert client.get("/static/app.js", headers={"authorization": "Bearer right"}).status_code == 200
    assert client.post("/sign-in", data={"token": "wrong"}).status_code == 401
    assert client.post("/sign-in", data={"token": "right"}).status_code == 303
    assert client.get("/static/app.js").status_code == 200


@pytest.mark.skipif(not PG, reason="needs CONCLAVE_TEST_PG")
def test_sql_box_reads_tables_and_nothing_else(monkeypatch, tmp_path):
    file = tmp_path / "key.pem"
    file.write_text("private")
    with psycopg.connect(f"{PG}/postgres", autocommit=True) as conn:
        conn.execute("drop database if exists observatory_test with (force)")
        conn.execute("create database observatory_test")
        conn.execute("drop role if exists observatory_test_reader")
        conn.execute("create role observatory_test_reader login")
        conn.execute("grant pg_read_all_data, pg_read_all_stats to observatory_test_reader")
        with psycopg.connect(f"{PG}/observatory_test", autocommit=True) as app:
            app.execute("create table message (body text)")
            app.execute("insert into message values ('hello')")
        monkeypatch.setattr(db, "CONCLAVE_DATABASES", ("observatory_test",))
        try:
            monkeypatch.setattr(db, "PG_BASE", PG)
            with pytest.raises(ValueError, match="read-only database login"):
                db.run_readonly_sql("observatory_test", "select 1")

            monkeypatch.setattr(db, "PG_BASE", f"postgresql://observatory_test_reader@{PG.rpartition('@')[2]}")
            assert db.run_readonly_sql("observatory_test", "select body from message")["rows"] == [{"body": "hello"}]
            assert db.count_rows("observatory_test", "message") == 1
            for sql in [f"select pg_read_file('{Path(file)}')", f"select pg_terminate_backend({conn.info.backend_pid})"]:
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    db.run_readonly_sql("observatory_test", sql)
        finally:
            conn.execute("drop database observatory_test with (force)")
            conn.execute("drop role observatory_test_reader")
