"""Tests for the local observability CLI and docker-compose.obs.yml security boundaries."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import psycopg
import pytest

from observability import (
    audit_files,
    command_line,
    databases,
    harness_files,
    investigating,
    log_search,
    safe_paths,
    sandbox_files,
    scrubbing,
    trace_ids,
    trace_rows,
    trace_tree,
)

PG = os.environ.get("CONCLAVE_TEST_PG", "").rstrip("/")
PLATFORM = Path(__file__).resolve().parents[1]


def test_compose_files_bind_loopback_and_harden_grafana():
    obs_text = (PLATFORM / "docker-compose.obs.yml").read_text()
    main_text = (PLATFORM / "docker-compose.yml").read_text()
    assert 'GF_SERVER_DOMAIN: "127.0.0.1"' in obs_text
    assert 'GF_SERVER_ENFORCE_DOMAIN: "true"' in obs_text
    assert 'GF_SERVER_ROOT_URL: "http://127.0.0.1:${CONCLAVE_OBS_PORT:-3000}/"' in obs_text
    assert 'GF_AUTH_ANONYMOUS_ORG_ROLE: "Viewer"' in obs_text
    assert 'GF_USERS_VIEWERS_CAN_EDIT: "true"' in obs_text
    assert 'GF_AUTH_DISABLE_LOGIN_FORM: "true"' in obs_text
    assert 'GF_AUTH_BASIC_ENABLED: "false"' in obs_text
    assert "otel-lgtm" not in main_text
    for text in (obs_text, main_text):
        for line in text.splitlines():
            s = line.strip()
            if ("ports:" in s and "[" in s) or (
                s.startswith('- "') and ":" in s and any(p in s for p in (":3000", ":4317", ":4318", ":5432"))
            ):
                assert "127.0.0.1:" in s


def test_secret_scrubbing_and_path_jail(tmp_path):
    assert (
        scrubbing.scrub_text("Authorization: Bearer secret_token_1234567890") == "Authorization: [REDACTED]"
    )
    assert scrubbing.scrub_obj({"api_key": "abc", "nested": {"password": "pw", "ok": "hi"}}) == {
        "api_key": "[REDACTED]",
        "nested": {"password": "[REDACTED]", "ok": "hi"},
    }
    inside = tmp_path / "a.txt"
    inside.write_text("ok")
    assert safe_paths.safe_resolve_under(tmp_path, "a.txt") == inside.resolve()
    with pytest.raises(ValueError, match="escapes"):
        safe_paths.safe_resolve_under(tmp_path, "../outside.txt")


def test_sandbox_workspace_excludes_ctl_case_traversal_and_symlinks(tmp_path, monkeypatch):
    monkeypatch.setattr(sandbox_files, "SANDBOX_DIR", tmp_path)
    sbx = tmp_path / "sbx_1"
    (sbx / "ctl").mkdir(parents=True)
    (sbx / "ctl" / "secret.key").write_text("do-not-read")
    (sbx / "work").mkdir(parents=True)
    (sbx / "work" / "out.txt").write_text("Bearer super_secret_token_abcdef123456")
    (sbx / "work" / "link.txt").symlink_to(sbx / "ctl" / "secret.key")
    (sbx / "work" / "link_in.txt").symlink_to(sbx / "work" / "out.txt")

    old = tmp_path / "sbx_old"
    (old / "ctl").mkdir(parents=True)
    (old / "ctl" / "token.txt").write_text("secret-ctl")
    (old / "ok.txt").write_text("visible")

    assert [f["rel_path"] for f in sandbox_files.list_sandbox_files("sbx_1")] == ["out.txt"]
    assert [f["rel_path"] for f in sandbox_files.list_sandbox_files("sbx_old")] == ["ok.txt"]
    assert sandbox_files.read_sandbox_file("sbx_1", "out.txt")["content"] == "[REDACTED]"

    for bad_id in (".", "..", "sbx_1/ctl", "../sbx_1"):
        with pytest.raises(ValueError):
            sandbox_files.list_sandbox_files(bad_id)
        with pytest.raises(ValueError):
            sandbox_files.read_sandbox_file(bad_id, "secret.key")

    for bad_rel in ("link.txt", "link_in.txt"):
        with pytest.raises(FileNotFoundError):
            sandbox_files.read_sandbox_file("sbx_1", bad_rel)
    with pytest.raises(FileNotFoundError):
        sandbox_files.read_sandbox_file("sbx_old", "CTL/token.txt")
    with pytest.raises(FileNotFoundError):
        sandbox_files.read_sandbox_file("sbx_old", "ctl/token.txt")
    with pytest.raises(FileNotFoundError):
        sandbox_files.read_sandbox_file("sbx_1", "../ctl/secret.key")


def test_harness_jsonl_summary_tolerates_malformed_lines(tmp_path, monkeypatch):
    monkeypatch.setattr(harness_files, "HARNESS_DIR", tmp_path)
    tdir = tmp_path / "task_1"
    tdir.mkdir()
    lines = [
        "123",
        json.dumps({"seq": 0, "writes": None}),
        json.dumps(
            {
                "seq": 1,
                "writes": [
                    None,
                    {
                        "type": "entry",
                        "value": {
                            "conversationId": 1,
                            "kind": "pi.assistant",
                            "model": [
                                {"model": "bad", "usage": {"input": [1], "cost": {"total": float("inf")}}}
                            ],
                        },
                    },
                    {
                        "type": "entry",
                        "value": {
                            "conversationId": 1,
                            "kind": "pi.assistant",
                            "model": [
                                {
                                    "model": "claude-sonnet",
                                    "usage": {
                                        "input": 100,
                                        "output": 50,
                                        "cacheRead": 200,
                                        "totalTokens": 350,
                                        "cost": {"total": 0.012},
                                    },
                                }
                            ],
                        },
                    },
                    {
                        "type": "entry",
                        "value": {
                            "conversationId": 1,
                            "kind": "pi.tool-result",
                            "model": [{"isError": False}],
                        },
                    },
                    {"type": "submission", "value": {"conversationId": 1, "status": "completed"}},
                ],
            }
        ),
    ]
    (tdir / "main.jsonl").write_text("\n".join(lines))
    stats = harness_files.harness_stats()
    assert stats["totals"]["harness_tasks"] == 1
    assert stats["totals"]["turns"] == 2
    assert stats["totals"]["tool_calls"] == 1
    assert stats["totals"]["total_cost"] == 0.012
    assert stats["totals"]["cache_hit_pct"] == 66.7


def test_worm_chain_verification_detects_tamper_and_missing_anchor(tmp_path, monkeypatch):
    monkeypatch.setattr(audit_files, "AUDIT_DIR", tmp_path)
    b1_path = tmp_path / "batch1.jsonl"
    b1_bytes = b'{"op":"test"}\n'
    b1_path.write_bytes(b1_bytes)
    h1 = "sha256:" + hashlib.sha256(audit_files.GENESIS_HASH.encode() + b"\n" + b1_bytes).hexdigest()
    rows = [
        {
            "batch_seq": 1,
            "export_id": "exp_1",
            "record_count": 1,
            "prev_hash": audit_files.GENESIS_HASH,
            "bundle_hash": h1,
            "s3_uri": f"file://{b1_path}",
        }
    ]
    monkeypatch.setattr(audit_files, "query_all", lambda db, sql, params=(): rows)
    monkeypatch.setattr(databases, "query_all", lambda db, sql, params=(): rows)
    monkeypatch.setattr(sandbox_files, "query_all", lambda db, sql, params=(): rows)
    monkeypatch.setattr(trace_rows, "query_all", lambda db, sql, params=(): rows)

    missing = audit_files.verify_worm_chain()
    assert missing["verified"] is False and missing["anchor_ok"] is False

    (tmp_path / "head.json").write_text(json.dumps({"batch_seq": 1, "bundle_hash": h1}))
    assert audit_files.verify_worm_chain()["verified"] is True

    b1_path.write_bytes(b'{"op":"tampered"}\n')
    res = audit_files.verify_worm_chain()
    assert res["verified"] is False
    assert any("tamper" in e.lower() for e in res["errors"])


def test_cli_returns_clean_error_without_traceback(capsys):
    rc = command_line.main(["sandbox", "ls", "../escape"])
    assert rc == 1
    assert "error:" in capsys.readouterr().err


def test_trace_and_logs_unified_investigation(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(log_search, "LOGS_DIR", tmp_path / "logs")
    monkeypatch.setattr(harness_files, "HARNESS_DIR", tmp_path / "harness")
    monkeypatch.setattr(investigating, "fetch_tempo_trace", lambda tid: (False, []))
    (tmp_path / "logs").mkdir()
    tid = "6952be24deadbeef0123456789abcdef"
    assert trace_ids.normalize_trace_id(tid) == tid
    assert trace_ids.normalize_trace_id(f"00-{tid}-0102030405060708-01") == tid
    assert trace_ids.normalize_trace_id("1-6952be24-deadbeef0123456789abcdef") == tid
    with pytest.raises(ValueError):
        trace_ids.normalize_trace_id("not-a-trace")

    (tmp_path / "logs" / "edge.log").write_text(
        json.dumps(
            {
                "ts": "2026-12-29T18:00:00.100Z",
                "level": "INFO",
                "service": "conclave-edge-api",
                "event": "http.request",
                "msg": "POST /api/spaces -> 201",
                "trace_id": tid,
                "span_id": "1111222233334444",
                "task_id": "t_unified_1",
            }
        )
        + "\n"
    )
    (tmp_path / "logs" / "session.log").write_text(
        json.dumps(
            {
                "ts": "2026-12-29T18:00:00.120Z",
                "level": "ERROR",
                "service": "conclave-session",
                "event": "token.denied",
                "msg": "denied Bearer secret_token_abcdefgh123456",
                "trace_id": tid,
                "span_id": "5555666677778888",
                "task_id": "t_unified_1",
            }
        )
        + "\n"
    )
    report = investigating.investigate_trace(f"00-{tid}-1111222233334444-01", include_db=False)
    assert report["trace_id"] == tid
    assert report["xray_trace_id"] == f"1-{tid[:8]}-{tid[8:]}"
    assert report["summary"]["services"] == ["conclave-edge-api", "conclave-session"]
    assert report["summary"]["log_count"] == 2
    assert report["summary"]["error_count"] == 1
    assert report["summary"]["task_ids"] == ["t_unified_1"]
    assert "secret_token_abcdefgh123456" not in json.dumps(report)

    latest_one = log_search.query_logs(trace_id=tid, limit=1)
    assert len(latest_one) == 1 and latest_one[0]["service"] == "conclave-session"

    monkeypatch.setattr(
        audit_files, "query_all", lambda *a, **kw: (_ for _ in ()).throw(OSError("db unreachable"))
    )
    monkeypatch.setattr(
        databases, "query_all", lambda *a, **kw: (_ for _ in ()).throw(OSError("db unreachable"))
    )
    monkeypatch.setattr(
        sandbox_files, "query_all", lambda *a, **kw: (_ for _ in ()).throw(OSError("db unreachable"))
    )
    monkeypatch.setattr(
        trace_rows, "query_all", lambda *a, **kw: (_ for _ in ()).throw(OSError("db unreachable"))
    )
    err_report = investigating.investigate_trace(tid, include_db=True)
    assert err_report["summary"].get("db_errors")

    tree = trace_tree.render_trace_tree(report)
    assert (
        tid in tree
        and f"1-{tid[:8]}-{tid[8:]}" in tree
        and "conclave-edge-api" in tree
        and "conclave-session" in tree
    )

    assert command_line.main(["trace", tid, "--no-db", "--format", "tree"]) == 0
    assert tid in capsys.readouterr().out
    assert command_line.main(["logs", "--trace-id", tid, "--level", "ERROR"]) == 0
    parsed = json.loads(capsys.readouterr().out)
    assert len(parsed) == 1 and parsed[0]["service"] == "conclave-session"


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
        monkeypatch.setattr(command_line, "CONCLAVE_DATABASES", ("observatory_test",))
        monkeypatch.setattr(databases, "CONCLAVE_DATABASES", ("observatory_test",))
        try:
            monkeypatch.setattr(databases, "PG_BASE", PG)
            with pytest.raises(ValueError, match="read-only"):
                databases.run_readonly_sql("observatory_test", "select 1")

            monkeypatch.setattr(
                databases, "PG_BASE", f"postgresql://observatory_test_reader@{PG.rpartition('@')[2]}"
            )
            assert databases.run_readonly_sql("observatory_test", "select body from message")["rows"] == [
                {"body": "hello"}
            ]
            assert (
                databases.run_readonly_sql("observatory_test", "select body from message", max_rows=-1)[
                    "row_count"
                ]
                == 1
            )
            assert databases.count_rows("observatory_test", "message") == 1
            for sql in [
                f"select pg_read_file('{Path(file)}')",
                f"select pg_terminate_backend({conn.info.backend_pid})",
            ]:
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    databases.run_readonly_sql("observatory_test", sql)
        finally:
            conn.execute("drop database observatory_test with (force)")
            conn.execute("drop role observatory_test_reader")
