"""Tests for the Agent Plinko trajectory builder and local observability web frontend."""

from __future__ import annotations

import json
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from observability import access_guard, harness_files, log_search, server
from observability.plinko import galton, harness_meta, lanes, lists, space_runs, task_board


def _sample_harness(path, *, with_subagent: bool = True):
    records = [
        {
            "seq": 1,
            "writes": [
                {
                    "type": "entry",
                    "value": {
                        "conversationId": 1,
                        "kind": "pi.user",
                        "model": [
                            {"content": "Check Northwind exposure with Bearer secret_tok_12345678901234"}
                        ],
                    },
                }
            ],
        },
        {
            "seq": 2,
            "writes": [
                {
                    "type": "entry",
                    "value": {
                        "conversationId": 1,
                        "kind": "pi.assistant",
                        "model": [
                            {
                                "model": "test-model",
                                "usage": {
                                    "input": 500,
                                    "output": 100,
                                    "cacheRead": 200,
                                    "totalTokens": 800,
                                    "cost": {"total": 0.02},
                                },
                                "content": [
                                    {"type": "thinking", "thinking": "Inspecting warehouse and docs"},
                                    {
                                        "type": "toolCall",
                                        "id": "tc_1",
                                        "name": "store1__query",
                                        "arguments": {"kind": "exposure"},
                                    },
                                    {
                                        "type": "toolCall",
                                        "id": "tc_2",
                                        "name": "docs__search",
                                        "arguments": {"q": "Northwind"},
                                    },
                                ],
                            }
                        ],
                    },
                },
                {
                    "type": "entry",
                    "value": {
                        "conversationId": 1,
                        "kind": "pi.tool-result",
                        "model": [
                            {
                                "toolCallId": "tc_1",
                                "isError": True,
                                "content": [{"type": "text", "text": "invalid group_by"}],
                            }
                        ],
                    },
                },
                {
                    "type": "entry",
                    "value": {
                        "conversationId": 1,
                        "kind": "pi.tool-result",
                        "model": [
                            {
                                "toolCallId": "tc_2",
                                "isError": False,
                                "content": [{"type": "text", "text": "3 passages"}],
                            }
                        ],
                    },
                },
            ],
        },
    ]
    if with_subagent:
        records.extend(
            [
                {
                    "seq": 3,
                    "writes": [
                        {
                            "type": "entry",
                            "value": {
                                "conversationId": 1,
                                "kind": "pi.assistant",
                                "model": [
                                    {
                                        "model": "test-model",
                                        "usage": {"totalTokens": 900, "cost": {"total": 0.03}},
                                        "content": [
                                            {
                                                "type": "toolCall",
                                                "id": "tc_3",
                                                "name": "delegate",
                                                "arguments": {"role": "reviewer"},
                                            }
                                        ],
                                    }
                                ],
                            },
                        },
                        {
                            "type": "entry",
                            "value": {
                                "conversationId": 42,
                                "kind": "pi.assistant",
                                "model": [
                                    {
                                        "model": "test-model",
                                        "usage": {"totalTokens": 400, "cost": {"total": 0.01}},
                                        "content": [
                                            {
                                                "type": "toolCall",
                                                "id": "tc_4",
                                                "name": "sandbox__python",
                                                "arguments": {"code": "1+1"},
                                            }
                                        ],
                                    }
                                ],
                            },
                        },
                        {
                            "type": "entry",
                            "value": {
                                "conversationId": 42,
                                "kind": "pi.assistant",
                                "model": [
                                    {
                                        "model": "test-model",
                                        "usage": {"totalTokens": 300, "cost": {"total": 0.01}},
                                        "content": [{"type": "text", "text": "Verified numbers."}],
                                    }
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
                                        "model": "test-model",
                                        "usage": {"totalTokens": 600, "cost": {"total": 0.02}},
                                        "content": [{"type": "text", "text": "Final cited answer."}],
                                    }
                                ],
                            },
                        },
                    ],
                }
            ]
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r) for r in records))


def test_tool_lane_mapping():
    assert lanes.tool_lane("room_files__read") == 0
    assert lanes.tool_lane("docs__search") == 0
    assert lanes.tool_lane("store1__query") == 1
    assert lanes.tool_lane("crm.get") == 2
    assert lanes.tool_lane("tool_search") == 3
    assert lanes.tool_lane("memory__search") == 3
    assert lanes.tool_lane("sandbox__python") == 4
    assert lanes.tool_lane("sandbox__office_create") == 5
    assert lanes.tool_lane("artifacts__create") == 6
    assert lanes.tool_lane("delegate") == 7
    assert lanes.tool_lane("actions.email_send") == 8
    assert lanes.tool_lane("conclave__start_session") == 8


def test_build_plinko_task_and_galton(tmp_path, monkeypatch):
    monkeypatch.setattr(harness_files, "HARNESS_DIR", tmp_path)
    monkeypatch.setattr(harness_meta, "HARNESS_DIR", tmp_path)
    monkeypatch.setattr(lists, "HARNESS_DIR", tmp_path)
    monkeypatch.setattr(lists, "_safe_query_all", lambda *a, **kw: [])
    monkeypatch.setattr(space_runs, "_safe_query_all", lambda *a, **kw: [])
    monkeypatch.setattr(task_board, "_safe_query_all", lambda *a, **kw: [])
    _sample_harness(tmp_path / "t_demo_1" / "main.jsonl", with_subagent=True)
    _sample_harness(tmp_path / "t_demo_2" / "main.jsonl", with_subagent=False)

    res = task_board.build_plinko_task("t_demo_1")
    assert res["taskId"] == "t_demo_1"
    assert "[REDACTED]" in res["prompt"]
    assert "secret_tok_12345678901234" not in json.dumps(res)
    assert res["totalCalls"] == 4
    assert res["totalErrors"] == 1
    assert res["convRoles"] == {"1": "lead", "42": "subagent-1"}
    assert res["outcomeSlot"] == "answer"

    with pytest.raises(ValueError):
        task_board.build_plinko_task("../escape")
    with pytest.raises(FileNotFoundError):
        task_board.build_plinko_task("t_missing_999")

    agg = galton.build_galton_aggregate(["t_demo_1", "t_demo_2"])
    assert agg["taskCount"] == 2
    assert agg["totalCalls"] == 6
    assert agg["totalErrors"] == 2
    assert len(agg["slots"]["answer"]) == 2


def test_obs_server_guard_and_endpoints(tmp_path, monkeypatch):
    monkeypatch.setattr(harness_files, "HARNESS_DIR", tmp_path)
    monkeypatch.setattr(harness_meta, "HARNESS_DIR", tmp_path)
    monkeypatch.setattr(lists, "HARNESS_DIR", tmp_path)
    monkeypatch.setattr(log_search, "LOGS_DIR", tmp_path / "logs")
    monkeypatch.setattr(lists, "_safe_query_all", lambda *a, **kw: [])
    monkeypatch.setattr(space_runs, "_safe_query_all", lambda *a, **kw: [])
    monkeypatch.setattr(task_board, "_safe_query_all", lambda *a, **kw: [])
    _sample_harness(tmp_path / "t_srv_1" / "main.jsonl", with_subagent=True)

    with pytest.raises(SystemExit):
        access_guard.GuardConfig("0.0.0.0", allowed_hosts=set(), token="")

    httpd = server.create_server("127.0.0.1", 0, allowed_hosts=set(), token="test-secret")
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        with urlopen(f"http://127.0.0.1:{port}/healthz") as r:
            health = json.loads(r.read())
            assert health["ok"] is True and health["service"] == "conclave-obs-ui"

        with pytest.raises(HTTPError) as exc_info:
            urlopen(Request(f"http://127.0.0.1:{port}/healthz", headers={"Host": "evil.example:8095"}))
        assert exc_info.value.code == 400

        with pytest.raises(HTTPError) as exc_info:
            urlopen(f"http://127.0.0.1:{port}/api/tasks")
        assert exc_info.value.code == 401

        auth_hdr = {"Authorization": "Bearer test-secret"}

        with urlopen(Request(f"http://127.0.0.1:{port}/", headers=auth_hdr)) as r:
            assert b"Agent Plinko Observatory" in r.read()
        with urlopen(
            Request(f"http://127.0.0.1:{port}/assets/board/single/single-board.js", headers=auth_hdr)
        ) as r:
            assert b"renderSingleBoard" in r.read()

        with pytest.raises(HTTPError) as exc_info:
            urlopen(Request(f"http://127.0.0.1:{port}/assets/%2e%2e/server.py", headers=auth_hdr))
        assert exc_info.value.code == 400

        with urlopen(Request(f"http://127.0.0.1:{port}/api/tasks", headers=auth_hdr)) as r:
            listed = json.loads(r.read())
            assert len(listed["tasks"]) == 1 and listed["tasks"][0]["taskId"] == "t_srv_1"

        with urlopen(Request(f"http://127.0.0.1:{port}/api/tasks/t_srv_1/plinko", headers=auth_hdr)) as r:
            pl = json.loads(r.read())
            assert pl["task"]["taskId"] == "t_srv_1" and pl["task"]["totalCalls"] == 4

        with urlopen(Request(f"http://127.0.0.1:{port}/api/galton?ids=t_srv_1", headers=auth_hdr)) as r:
            gl = json.loads(r.read())
            assert gl["galton"]["taskCount"] == 1

        with pytest.raises(HTTPError) as exc_info:
            urlopen(Request(f"http://127.0.0.1:{port}/api/spaces/ps_missing_999", headers=auth_hdr))
        assert exc_info.value.code == 404
        with pytest.raises(HTTPError) as exc_info:
            urlopen(Request(f"http://127.0.0.1:{port}/api/spaces/..%2Fbad", headers=auth_hdr))
        assert exc_info.value.code == 400
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_get_space_runs_returns_all_tasks_and_children(tmp_path, monkeypatch):
    monkeypatch.setattr(harness_files, "HARNESS_DIR", tmp_path)
    monkeypatch.setattr(harness_meta, "HARNESS_DIR", tmp_path)
    monkeypatch.setattr(lists, "HARNESS_DIR", tmp_path)
    _sample_harness(tmp_path / "t_root_1" / "main.jsonl", with_subagent=True)

    def fake_query(_db, sql, params=()):
        if "FROM space" in sql:
            return [
                {
                    "space_id": "ps_demo_123",
                    "name": "Northwind Credit Memo",
                    "kind": "personal",
                    "created_by": "kevin",
                    "current_epoch": 2,
                    "division_id": None,
                    "created_at": "2026-12-30T10:00:00",
                }
            ]
        if "parent_task_id IS NOT NULL" in sql:
            return [
                {
                    "task_id": "t_child_1",
                    "root_task_id": "t_root_1",
                    "parent_task_id": "t_root_1",
                    "agent_role": "subagent",
                    "status": "done",
                    "duration_sec": 12.4,
                }
            ]
        return [
            {
                "task_id": "t_root_1",
                "root_task_id": "t_root_1",
                "space_id": "ps_demo_123",
                "space_name": "Northwind Credit Memo",
                "space_kind": "personal",
                "agent_role": "lead",
                "purpose": "chat",
                "status": "done",
                "requested_by": "kevin",
                "created_at": "2026-12-30T10:00:00",
                "ended_at": "2026-12-30T10:01:00",
                "trace_id": None,
                "duration_sec": 60.0,
                "child_count": 1,
                "deny_count": 0,
                "approval_count": 0,
                "artifact_count": 0,
            },
            {
                "task_id": "t_root_no_harness",
                "root_task_id": "t_root_no_harness",
                "space_id": "ps_demo_123",
                "space_name": "Northwind Credit Memo",
                "space_kind": "personal",
                "agent_role": "lead",
                "purpose": "chat",
                "status": "running",
                "requested_by": "kevin",
                "created_at": "2026-12-30T10:02:00",
                "ended_at": None,
                "trace_id": None,
                "duration_sec": 5.0,
                "child_count": 0,
                "deny_count": 0,
                "approval_count": 0,
                "artifact_count": 0,
            },
        ]

    monkeypatch.setattr(lists, "_safe_query_all", fake_query)
    monkeypatch.setattr(space_runs, "_safe_query_all", fake_query)
    monkeypatch.setattr(task_board, "_safe_query_all", fake_query)
    res = space_runs.get_space_runs("ps_demo_123")
    assert res["space"]["spaceId"] == "ps_demo_123"
    assert res["space"]["rootTaskCount"] == 2
    assert res["space"]["subagentCount"] == 1
    assert res["space"]["harnessTaskCount"] == 1
    assert [t["taskId"] for t in res["tasks"]] == ["t_root_1", "t_root_no_harness"]
    assert res["tasks"][0]["children"][0]["taskId"] == "t_child_1"
    assert res["tasks"][1]["hasHarness"] is False
