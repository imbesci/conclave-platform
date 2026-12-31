from __future__ import annotations

import os

import httpx

from e2e.canaries.helpers import CANARIES, SERVICE_TOKEN, ask, client, personal, room, wait_for


def test_division_space_scope_threads_and_inbox(stack_is_up):
    ana = client("ana")
    ana.post("/api/spaces/div-credit/join")
    task = ask("ana", "div-credit", "Northwind client notes and exposure")
    answer = wait_for("ana", "div-credit", task)["body"]["text"]
    assert "exp-northwind" in answer
    assert "crm-" not in answer, "per-person client notes never reach a space whose audience is set by policy"
    assert not any(c in answer for c in CANARIES.values())

    root_id = ana.post("/api/spaces/div-credit/messages", json={"text": "Morning brief note"}).json()[
        "message_id"
    ]
    assert (
        ana.post(
            "/api/spaces/div-credit/messages", json={"text": "Follow-up in thread", "thread_root_id": root_id}
        ).status_code
        == 201
    )
    replies = ana.get(f"/api/spaces/div-credit/messages?thread_root_id={root_id}").json()
    assert len(replies) == 1 and replies[0]["body"]["text"] == "Follow-up in thread"
    inbox = ana.get("/api/inbox").json()
    assert "approvals" in inbox and "finished" in inbox and "mentions" in inbox


def test_lead_runs_sandbox_calculation_directly(stack_is_up):
    space = personal("ana")
    task = ask("ana", space, "Compute the total Northwind exposure")
    msg = wait_for("ana", space, task)
    assert "ready" in msg["body"]["text"]
    details = client("ana").get(f"/api/runs/{task}/details").json()
    roles = {c["agent_role"] for c in details["children"]}
    assert roles == {"lead"}, f"lead runs sandbox computation directly without analyst child: {roles}"
    assert details["task"]["status"] == "done"


def test_revocation_cancels_in_flight_room_task_immediately(stack_is_up):
    session_url = os.environ.get("CONCLAVE_SESSION_URL", "http://localhost:8101")
    token = SERVICE_TOKEN
    svc_headers = {"Authorization": f"Bearer {token}", "X-Conclave-Service": "e2e"}
    space = room("ana", ["ben"])
    task = ask("ben", space, "Summarise Northwind exposure and email ana")
    wait_for("ben", space, task, kind="approval")
    try:
        r = httpx.post(
            f"{session_url}/v1/entitlements/events",
            headers=svc_headers,
            json={"principal_id": "ben", "group_id": "credit", "op": "remove"},
            timeout=10,
        )
        r.raise_for_status()
        run = client("ben").get(f"/api/runs/{task}").json()
        assert run["status"] == "cancelled", "revoking credit must immediately cancel the pinned room task"
    finally:
        httpx.post(
            f"{session_url}/v1/entitlements/events",
            headers=svc_headers,
            json={"principal_id": "ben", "group_id": "credit", "op": "add"},
            timeout=10,
        ).raise_for_status()
