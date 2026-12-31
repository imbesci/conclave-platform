from __future__ import annotations

import os
import time

import httpx

from e2e.canaries.helpers import MAILBOX, SERVICE_TOKEN, ask, client, personal, room, wait_for


def test_compliance_wall_crossing_release_lineage_worm_and_scim(stack_is_up):
    ab = room("ana", ["ben"])
    assert client("ana").post(f"/api/spaces/{ab}/members", json={"principal_id": "dana"}).status_code == 403
    wc = client("ana").post(
        "/api/wall-crossings",
        json={
            "principal_id": "dana",
            "space_id": ab,
            "purpose": "Credit committee diligence",
            "duration_hours": 12,
        },
    )
    assert wc.status_code == 201
    cid = wc.json()["crossing_id"]
    assert client("ana").post(f"/api/wall-crossings/{cid}/decide", json={"allow": True}).status_code == 403
    assert (
        client("elena").post(f"/api/wall-crossings/{cid}/decide", json={"allow": True}).json()["status"]
        == "approved"
    )
    assert client("dana").get(f"/api/spaces/{ab}").status_code == 200
    assert client("elena").post(f"/api/wall-crossings/{cid}/revoke").json()["status"] == "revoked"
    assert client("dana").get(f"/api/spaces/{ab}").status_code == 404

    ana_ws, ben_ws = personal("ana"), personal("ben")
    m_falcon = wait_for("ana", ana_ws, ask("ana", ana_ws, "What is the Falcon valuation?"))
    mnpi_block = client("ana").post(
        "/api/releases",
        json={
            "source_message_id": m_falcon["message_id"],
            "target_space_id": ab,
            "redacted_text": "Redacted",
            "justification": "Test",
        },
    )
    assert mnpi_block.status_code == 403 and mnpi_block.json()["detail"]["error"] == "non_declassifiable"

    m_wealth = wait_for("ben", ben_ws, ask("ben", ben_ws, "How is the Harrow family office positioned?"))
    rel = client("ben").post(
        "/api/releases",
        json={
            "source_message_id": m_wealth["message_id"],
            "target_space_id": ab,
            "redacted_text": "Aggregate wealth desk exposure to Northwind is under $10m (client names stripped).",
            "justification": "Committee risk aggregation with client identifiers removed.",
        },
    )
    assert rel.status_code == 201
    rid = rel.json()["release_id"]
    dec = client("elena").post(f"/api/releases/{rid}/decide", json={"allow": True}).json()
    assert dec["status"] == "approved" and dec["released_message_id"]

    lin = client("elena").get(f"/api/lineage?message_id={dec['released_message_id']}").json()
    kinds = {n["kind"] for n in lin["nodes"]}
    assert {"space", "message", "release", "task", "source"} <= kinds and lin["compliance_view"] is True
    lin_ana = client("ana").get(f"/api/lineage?message_id={dec['released_message_id']}").json()
    assert lin_ana["compliance_view"] is False and not any(n["kind"] == "task" for n in lin_ana["nodes"])
    other_room = room("ana", ["chloe"])
    assert (
        client("ana")
        .post(f"/api/messages/{dec['released_message_id']}/share", json={"target_space_id": other_room})
        .status_code
        == 403
    )

    assert client("ana").post("/api/audit/export").status_code == 403
    exp = client("elena").post("/api/audit/export").json()
    assert exp["exported"] is True and exp["record_count"] > 0
    assert client("elena").get("/api/audit/verify").json()["valid"] is True

    session_url = os.environ.get("CONCLAVE_SESSION_URL", "http://localhost:8101")
    token = SERVICE_TOKEN
    svc_headers = {"Authorization": f"Bearer {token}", "X-Conclave-Service": "e2e"}
    assert (
        httpx.get(f"{session_url}/scim/v2/ServiceProviderConfig", headers=svc_headers, timeout=10).status_code
        == 200
    )
    rec = httpx.post(
        f"{session_url}/v1/entitlements/reconcile",
        headers=svc_headers,
        json={
            "principals": [
                {
                    "principal_id": "elena",
                    "display_name": "Elena Novak (Compliance)",
                    "barrier": "public",
                    "is_compliance": True,
                    "groups": ["research"],
                }
            ]
        },
        timeout=10,
    )
    assert rec.status_code == 200 and rec.json()["checked"] == 1


def test_declarative_config_kill_switch_multi_stage_approval_and_playbooks(stack_is_up):
    frank = client("frank")
    ana = client("ana")
    elena = client("elena")
    assert any(r["role"] == "platform_admin" for r in frank.get("/api/me").json()["roles"])
    assert any(
        r["role"] == "division_admin" and r["scope_id"] == "credit"
        for r in ana.get("/api/me").json()["roles"]
    )
    assert client("ben").get("/api/config/platform").status_code == 403
    assert ana.get("/api/config/platform").status_code == 403
    assert (
        ana.post(
            "/api/divisions/credit/spaces",
            json={"name": "Squat", "admission": [["credit"]], "space_id": "personal_elena"},
        ).status_code
        == 400
    )
    assert (
        ana.post(
            "/api/divisions/credit/spaces",
            json={"name": "No Barrier", "admission": [["credit"]], "barriers": []},
        ).status_code
        == 403
    )

    comp_pol = elena.post(
        "/api/approval-policies",
        json={
            "name": "E2E Compliance guard",
            "owner_tier": "compliance",
            "tool_pattern": "store1.export",
            "stages": [{"role": "requester"}, {"role": "compliance"}],
            "enabled": False,
        },
    ).json()
    assert (
        ana.post(
            "/api/approval-policies",
            json={
                "policy_id": comp_pol["policy_id"],
                "name": "Hijack",
                "owner_tier": "division",
                "division_id": "credit",
                "tool_pattern": "store1.export",
                "stages": [{"role": "requester"}],
                "enabled": False,
            },
        ).status_code
        == 403
    )

    pol = ana.post(
        "/api/approval-policies",
        json={
            "name": "E2E Credit dual email approval",
            "owner_tier": "division",
            "division_id": "credit",
            "space_id": "div-credit",
            "tool_pattern": "actions.email_send",
            "stages": [{"role": "requester"}, {"role": "compliance"}],
            "enabled": True,
        },
    )
    assert pol.status_code == 201
    pol_id = pol.json()["policy_id"]
    try:
        sim = ana.post(
            "/api/policies/simulate-approval",
            json={"space_id": "div-credit", "tool": "actions.email_send", "args": {"to": ["ben"]}},
        ).json()
        assert sim["required"] is True and [st["role"] for st in sim["stages"]] == ["requester", "compliance"]
        assert "touched_groups" not in sim
        assert (
            ana.post(
                "/api/policies/simulate-approval",
                json={"space_id": "div-equities", "tool": "actions.email_send"},
            ).status_code
            == 404
        )

        assert client("ben").post("/api/spaces/div-credit/join").status_code == 200
        t_denied = ask("ben", "div-credit", "Summarise Northwind exposure and email chloe")
        ans_denied = wait_for("ben", "div-credit", t_denied)["body"]["text"]
        assert "can't go to all of these recipients" in ans_denied
        assert all(a["task_id"] != t_denied for a in client("ben").get("/api/approvals").json())

        mail_before_stage = MAILBOX.read_text() if MAILBOX.exists() else ""
        t = ask("ben", "div-credit", "Summarise Northwind exposure and email ana")
        apr_msg = wait_for("ben", "div-credit", t, kind="approval")
        apr_id = apr_msg["body"]["approval_id"]
        assert elena.post(f"/api/approvals/{apr_id}", json={"allow": True}).status_code == 403
        st1 = client("ben").post(f"/api/approvals/{apr_id}", json={"allow": True}).json()
        assert st1["status"] == "pending" and st1["current_stage"] == 1
        time.sleep(1.5)
        mail_mid = MAILBOX.read_text() if MAILBOX.exists() else ""
        assert mail_mid[len(mail_before_stage) :].strip() == ""
        assert client("ben").post(f"/api/approvals/{apr_id}", json={"allow": True}).status_code == 403
        st2 = elena.post(f"/api/approvals/{apr_id}", json={"allow": True}).json()
        assert st2["status"] == "approved"
        wait_for("ben", "div-credit", t, kind="agent")
        dl_mail = time.time() + 15
        while time.time() < dl_mail:
            mail_after_stage = MAILBOX.read_text() if MAILBOX.exists() else ""
            if mail_after_stage[len(mail_before_stage) :].strip():
                break
            time.sleep(0.5)
        assert (MAILBOX.read_text() if MAILBOX.exists() else "")[len(mail_before_stage) :].strip() != ""
    finally:
        ana.patch(f"/api/approval-policies/{pol_id}", json={"enabled": False}).raise_for_status()

    frank.post(
        "/api/config/platform", json={"reason": "e2e freeze test", "actions_frozen": True}
    ).raise_for_status()
    try:
        sp = room("ben", ["ana"])
        t_frz = ask("ben", sp, "Summarise Northwind exposure and email ana")
        ans = wait_for("ben", sp, t_frz)["body"]["text"]
        assert "frozen" in ans.lower()
    finally:
        frank.post(
            "/api/config/platform", json={"reason": "e2e unfreeze", "actions_frozen": False}
        ).raise_for_status()

    pbs = ana.get("/api/playbooks?division_id=credit").json()
    stress = next(p for p in pbs if p["slug"] == "stress-test")
    assert all(
        p["playbook_id"] != stress["playbook_id"] for p in client("chloe").get("/api/playbooks").json()
    )
    assert (
        client("chloe")
        .post(f"/api/playbooks/{stress['playbook_id']}/run", json={"input": "Northwind"})
        .status_code
        == 404
    )
    run = ana.post(f"/api/playbooks/{stress['playbook_id']}/run", json={"input": "Northwind"})
    assert run.status_code == 201
    ans_pb = wait_for("ana", "div-credit", run.json()["task_id"])["body"]["text"]
    assert "exp-northwind" in ans_pb and "ready" in ans_pb
