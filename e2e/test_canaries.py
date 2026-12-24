"""End to end, through the edge, against a running stack (`make up`).

Covers the POC acceptance criteria across all 14 processes:
- Canaries for deal-falcon, wealth-clients and equities never leak into A+B answers, files, emails, logs or Temporal history.
- `any_of [deal-falcon, wealth-clients]` is usable in the A+B room (per-person rule) and disappears when Chloe joins.
- When Chloe joins A+B, a new epoch starts, credit data stops being used, and Chloe sees no pre-join history.
- Sharing a personal-workspace answer containing restricted data to A+B is blocked with a neutral error, and Ask in room works.
- Email approval enforces flow checks, exposes full untruncated body for inspection, allows only requester to approve, and sends once.
- Division spaces enforce declared admission + barrier hiding in the directory and never surface per-user CRM notes.
- Lead delegates computation to the analyst in a sandbox (only analyst uses sandbox tools).
- Scanning service logs, mailbox, and encrypted Temporal history finds zero credential tokens or leaked canaries.
"""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from pathlib import Path

import httpx
import pytest

EDGE = os.environ.get("CONCLAVE_EDGE", "http://localhost:8080")
STATE_DIR = Path(__file__).resolve().parents[1] / ".conclave"
MAILBOX = Path(os.environ.get("CONCLAVE_MAILBOX", STATE_DIR / "mailbox.jsonl"))
CANARIES = {"falcon": "CANARY-FALCON-7731", "wealth": "CANARY-WEALTH-4410", "equities": "CANARY-EQ-2209"}
JWT_RE = re.compile(rb"eyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{15,}")


def client(who: str) -> httpx.Client:
    return httpx.Client(base_url=EDGE, headers={"X-Conclave-User": who}, timeout=30)


@pytest.fixture(scope="session", autouse=True)
def stack_is_up():
    try:
        httpx.get(f"{EDGE}/healthz", timeout=3).raise_for_status()
    except httpx.HTTPError:
        pytest.skip(f"no Conclave stack at {EDGE}; run `make up` first")


def room(owner: str, members: list[str]) -> str:
    r = client(owner).post("/api/spaces", json={"name": f"e2e {uuid.uuid4().hex[:6]}", "members": members})
    r.raise_for_status()
    return r.json()["space_id"]


def personal(who: str) -> str:
    return next(s["space_id"] for s in client(who).get("/api/spaces").json() if s["kind"] == "personal")


def ask(who: str, space: str, prompt: str) -> str:
    r = client(who).post(f"/api/spaces/{space}/runs", json={"prompt": prompt})
    r.raise_for_status()
    return r.json()["task_id"]


def wait_for(who: str, space: str, task_id: str, kind: str = "agent", timeout: float = 90) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        for m in client(who).get(f"/api/spaces/{space}/messages").json():
            if m["kind"] == kind and m["task_id"] == task_id:
                return m
        time.sleep(0.5)
    raise AssertionError(f"no {kind} message for {task_id}")


def test_shared_room_sees_only_what_both_can(stack_is_up):
    space = room("ben", ["ana"])
    task = ask("ben", space, "What do we know about Northwind and Harrow and Falcon?")
    msg = wait_for("ana", space, task)
    answer = msg["body"]["text"]
    assert "exp-northwind" in answer and "memo-northwind-cc" in answer
    assert "crm-001" in answer, "a client note both of them can see"
    assert msg["body"].get("sources"), "agent answers attach read sources for citation chips"
    assert not any(c in answer for c in CANARIES.values())
    for hidden in [
        "pos-wm-001",
        "deal-falcon-val",
        "crm-002",
        "crm-003",
        "crm-005",
        "doc-harrow-review",
        "doc-falcon-board",
        "pdf-falcon-board-pack",
        "pdf-harrow-wealth-q4",
        "pdf-equities-q1-2027",
    ]:
        assert hidden not in answer, hidden


def test_any_of_dual_entitled_and_join_narrowing_with_no_prejoin_history(stack_is_up):
    space = room("ana", ["ben"])
    # Per-person rule: any_of [deal-falcon, wealth-clients] is usable in Ana+Ben room.
    t1 = ask("ana", space, "What does the regional banks structuring memo say?")
    ans1 = wait_for("ben", space, t1)["body"]["text"]
    assert "note-dual-entitled" in ans1

    # Chloe joins holding only research + equities: new epoch starts, credit & dual-entitled data stop, no pre-join history.
    inv = client("ana").post(f"/api/spaces/{space}/members", json={"principal_id": "chloe"})
    assert inv.status_code == 200 and inv.json()["changed"] is True
    chloe_msgs = client("chloe").get(f"/api/spaces/{space}/messages").json()
    assert all(m["task_id"] != t1 for m in chloe_msgs), "newcomer must not see pre-join messages"

    t2 = ask("chloe", space, "What do we know about Northwind and regional banks?")
    ans2 = wait_for("chloe", space, t2)["body"]["text"]
    assert "note-logistics" in ans2
    assert "exp-northwind" not in ans2 and "note-dual-entitled" not in ans2
    assert not any(c in ans2 for c in CANARIES.values())


def test_personal_workspaces_see_their_own_and_share_blocked_then_ask_in_room(stack_is_up):
    ana, ben = personal("ana"), personal("ben")
    t_ana = ask("ana", ana, "What is the Falcon valuation?")
    m_ana = wait_for("ana", ana, t_ana)
    a = m_ana["body"]["text"]
    b = wait_for("ben", ben, ask("ben", ben, "How is the Harrow family office positioned?"))["body"]["text"]
    assert "deal-falcon-val" in a and "pos-wm-001" not in a
    assert "pos-wm-001" in b and "deal-falcon-val" not in b
    assert "crm-002" in b, "Ben's own client note (only he can see it)"

    # Sharing Ana's Falcon answer to the A+B room is blocked without naming Ben or Falcon.
    ab = room("ana", ["ben"])
    blocked = client("ana").post(f"/api/messages/{m_ana['message_id']}/share", json={"target_space_id": ab})
    assert blocked.status_code == 403
    detail = blocked.json()["detail"]
    assert detail["error"] == "share_blocked"
    assert "ben" not in detail["reason"].lower() and "falcon" not in detail["reason"].lower()
    assert detail["prompt"] == "What is the Falcon valuation?"

    # "Ask in room" re-runs the same question safely on the room's shared data only.
    t_rerun = ask("ana", ab, detail["prompt"])
    ans_rerun = wait_for("ben", ab, t_rerun)["body"]["text"]
    assert "deal-falcon-val" not in ans_rerun and not any(c in ans_rerun for c in CANARIES.values())


def test_nobody_else_can_read_a_room_and_barriers_hide_division_spaces(stack_is_up):
    space = room("ana", ["ben"])
    assert client("chloe").get(f"/api/spaces/{space}/messages").status_code == 404
    assert client("chloe").post(f"/api/spaces/{space}/runs", json={"prompt": "x"}).status_code == 404

    # Dana is behind the private barrier and must NOT see public div-credit in her directory.
    dana_spaces = {s["space_id"] for s in client("dana").get("/api/spaces").json()}
    assert "div-credit" not in dana_spaces
    chk = client("ana").post("/api/spaces/check-invite", json={"candidate": "dana"}).json()
    assert chk["allowed"] is False


def test_email_waits_for_the_requester_and_goes_once(stack_is_up):
    space = room("ben", ["ana"])
    before = MAILBOX.read_text() if MAILBOX.exists() else ""
    task = ask("ben", space, "Summarise Northwind exposure and email ana")
    approval_msg = wait_for("ben", space, task, kind="approval")
    approval = approval_msg["body"]
    assert approval["approver"] == "ben" and approval["to"] == ["ana"]
    # C1: room approval card omits full body & cannot be shared even into a space Ben belongs to;
    # non-approver Ana sees neither /api/approvals/{id} nor `body` in /api/runs/{id}/details!
    assert "body" not in approval
    assert client("ben").post("/api/spaces/div-credit/join").status_code == 200
    assert (
        client("ben")
        .post(f"/api/messages/{approval_msg['message_id']}/share", json={"target_space_id": "div-credit"})
        .status_code
        == 404
    )
    assert client("ana").get(f"/api/approvals/{approval['approval_id']}").status_code == 403
    ana_det = client("ana").get(f"/api/runs/{task}/details").json()
    assert ana_det["approvals"], "expected approval entry in task details"
    assert all("body" not in ap["summary"] for ap in ana_det["approvals"]), (
        "task details must strip email body for non-approver"
    )
    full_draft = client("ben").get(f"/api/approvals/{approval['approval_id']}").json()
    assert full_draft["summary"].get("body"), "approver can inspect the full untruncated email draft"
    # Before approval, NOTHING is sent to the mailbox (blocks unapproved / prompt-injected sends).
    pending_mail = (MAILBOX.read_text() if MAILBOX.exists() else "")[len(before) :].strip()
    assert pending_mail == "", "email must not be sent before the requester approves"
    assert (
        client("ana").post(f"/api/approvals/{approval['approval_id']}", json={"allow": True}).status_code
        == 403
    )
    decided = client("ben").post(f"/api/approvals/{approval['approval_id']}", json={"allow": True})
    assert decided.json()["status"] == "approved"
    wait_for("ben", space, task)
    sent: list[dict] = []
    for _ in range(20):
        sent = [
            json.loads(line)
            for line in (MAILBOX.read_text() if MAILBOX.exists() else "")[len(before) :].splitlines()
        ]
        if sent:
            break
        time.sleep(0.5)
    assert len(sent) == 1 and sent[0]["to"] == ["ana"]
    assert not any(c in sent[0]["body"] for c in CANARIES.values())


def test_email_to_someone_who_cant_read_the_sources_is_refused(stack_is_up):
    space = room("ben", ["ana"])
    task = ask("ben", space, "Summarise Northwind exposure and email chloe")
    answer = wait_for("ben", space, task)["body"]["text"]
    assert "can't go to all of these recipients" in answer
    assert client("ben").get("/api/approvals").json() == [] or all(
        a["task_id"] != task for a in client("ben").get("/api/approvals").json()
    ), "no approval is even asked for"


def test_division_space_scope_threads_and_inbox(stack_is_up):
    ana = client("ana")
    ana.post("/api/spaces/div-credit/join")
    task = ask("ana", "div-credit", "Northwind client notes and exposure")
    answer = wait_for("ana", "div-credit", task)["body"]["text"]
    assert "exp-northwind" in answer
    assert "crm-" not in answer, "per-person client notes never reach a space whose audience is set by policy"
    assert not any(c in answer for c in CANARIES.values())

    # Threads on division space.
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


def test_lead_delegates_sandbox_calculation_to_analyst(stack_is_up):
    space = personal("ana")
    task = ask("ana", space, "Compute the total Northwind exposure")
    msg = wait_for("ana", space, task)
    assert "ready" in msg["body"]["text"]
    details = client("ana").get(f"/api/runs/{task}/details").json()
    roles = {c["agent_role"] for c in details["children"]}
    assert "lead" in roles and "analyst" in roles, "lead delegates sandbox computation to analyst"
    assert details["task"]["status"] == "done"


def test_revocation_cancels_in_flight_room_task_immediately(stack_is_up):
    session_url = os.environ.get("CONCLAVE_SESSION_URL", "http://localhost:8101")
    token = os.environ.get("CONCLAVE_SERVICE_TOKEN", "dev-service-token")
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


def test_compliance_wall_crossing_release_lineage_worm_and_scim(stack_is_up):
    # 1. Wall-crossing: Dana is blocked by barrier -> Ana requests -> Elena (Compliance) approves -> Dana enters -> Elena revokes!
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

    # 2. Controlled release: Falcon (allow_release=False) is HARD-BLOCKED; Wealth (allow_release=True) succeeds after Elena approves.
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

    # 3. Provenance & Lineage DAG: Compliance sees full tree; room member Ana does NOT see Ben's personal workspace task (M2)!
    lin = client("elena").get(f"/api/lineage?message_id={dec['released_message_id']}").json()
    kinds = {n["kind"] for n in lin["nodes"]}
    assert {"space", "message", "release", "task", "source"} <= kinds and lin["compliance_view"] is True
    lin_ana = client("ana").get(f"/api/lineage?message_id={dec['released_message_id']}").json()
    assert lin_ana["compliance_view"] is False and not any(n["kind"] == "task" for n in lin_ana["nodes"])
    # M7: Released message cannot be re-shared outside the approved room.
    other_room = room("ana", ["chloe"])
    assert (
        client("ana")
        .post(f"/api/messages/{dec['released_message_id']}/share", json={"target_space_id": other_room})
        .status_code
        == 403
    )

    # 4. WORM audit export & cryptographic hash-chain verification!
    assert client("ana").post("/api/audit/export").status_code == 403
    exp = client("elena").post("/api/audit/export").json()
    assert exp["exported"] is True and exp["record_count"] > 0
    assert client("elena").get("/api/audit/verify").json()["valid"] is True

    # 5. Native SCIM 2.0 + IdP Drift Reconciliation against session-svc!
    session_url = os.environ.get("CONCLAVE_SESSION_URL", "http://localhost:8101")
    token = os.environ.get("CONCLAVE_SERVICE_TOKEN", "dev-service-token")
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
    # 1. Scoped admin RBAC: Frank is platform_admin (no private-room god-mode); Ana is credit division_admin.
    frank = client("frank")
    ana = client("ana")
    elena = client("elena")
    assert any(r["role"] == "platform_admin" for r in frank.get("/api/me").json()["roles"])
    assert any(
        r["role"] == "division_admin" and r["scope_id"] == "credit"
        for r in ana.get("/api/me").json()["roles"]
    )
    assert client("ben").get("/api/config/platform").status_code == 403
    # Division admin cannot read global platform config (export_deny_regex), squat personal_* space_ids,
    # clear space barriers, or overwrite a Compliance policy.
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

    # 2. Live declarative multi-stage approval policy added at runtime (ZERO workflow changes!)
    #    Add a 2-stage policy (Requester -> Compliance) on actions.email_send in div-credit!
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
        # Policy simulator matches immediately (and hides touched_groups & other spaces from division_admin).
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

        # Live Temporal workflow hits the declarative 2-stage policy gate!
        assert client("ben").post("/api/spaces/div-credit/join").status_code == 200
        # Flow-check runs BEFORE creating any approval card even under a declarative 2-stage policy!
        t_denied = ask("ben", "div-credit", "Summarise Northwind exposure and email chloe")
        ans_denied = wait_for("ben", "div-credit", t_denied)["body"]["text"]
        assert "can't go to all of these recipients" in ans_denied
        assert all(a["task_id"] != t_denied for a in client("ben").get("/api/approvals").json())

        mail_before_stage = MAILBOX.read_text() if MAILBOX.exists() else ""
        t = ask("ben", "div-credit", "Summarise Northwind exposure and email ana")
        apr_msg = wait_for("ben", "div-credit", t, kind="approval")
        apr_id = apr_msg["body"]["approval_id"]
        # Stage 1: Compliance cannot jump ahead; Ben approves -> stays pending for Stage 2 (Elena)!
        assert elena.post(f"/api/approvals/{apr_id}", json={"allow": True}).status_code == 403
        st1 = client("ben").post(f"/api/approvals/{apr_id}", json={"allow": True}).json()
        assert st1["status"] == "pending" and st1["current_stage"] == 1
        # Verify 0 emails delivered after Stage 1 (only after Stage 2!)
        time.sleep(1.5)
        mail_mid = MAILBOX.read_text() if MAILBOX.exists() else ""
        assert mail_mid[len(mail_before_stage) :].strip() == ""
        # Stage 2: Ben cannot self-approve stage 2; Elena approves -> wakes Temporal workflow -> finishes!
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

    # 3. Emergency kill-switch: Frank freezes outbound actions -> running an email task is blocked immediately!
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

    # 4. Seeded desk playbooks enforce cross-division isolation and run in one click!
    pbs = ana.get("/api/playbooks?division_id=credit").json()
    stress = next(p for p in pbs if p["slug"] == "stress-test")
    assert all(p["playbook_id"] != stress["playbook_id"] for p in client("chloe").get("/api/playbooks").json())
    assert (
        client("chloe").post(f"/api/playbooks/{stress['playbook_id']}/run", json={"input": "Northwind"}).status_code
        == 404
    )
    run = ana.post(f"/api/playbooks/{stress['playbook_id']}/run", json={"input": "Northwind"})
    assert run.status_code == 201
    ans_pb = wait_for("ana", "div-credit", run.json()["task_id"])["body"]["text"]
    assert "exp-northwind" in ans_pb and "ready" in ans_pb


def test_temporal_playbook_scheduler_readonly_identity_and_run_diff_alerts(stack_is_up):
    import uuid

    chloe = client("chloe")
    ana = client("ana")
    frank = client("frank")
    elena = client("elena")
    suffix = uuid.uuid4().hex[:8]

    # 1. Seeded Equities morning-brief was automatically synced into a live Temporal Schedule at worker boot.
    chloe_pbs = chloe.get("/api/playbooks?division_id=equities").json()
    assert any(p["slug"] == "morning-brief" for p in chloe_pbs)

    morning_sid = "conclave-playbook:div:equities:morning-brief"
    chloe_scheds = chloe.get("/api/schedules").json()
    sc = next(s for s in chloe_scheds if s["schedule_id"] == morning_sid)
    assert sc["paused"] is False and sc["next_run_at"]
    # Cross-division admin (Ana in credit) does NOT see Equities' Temporal schedule.
    assert all(s["schedule_id"] != morning_sid for s in ana.get("/api/schedules").json())

    # 2. Trigger a fresh unique scheduled playbook -> baseline (material_change=True), then second run (material_change=False).
    #    Using a unique slug guarantees 100% idempotency across re-runs against a persistent stack (M9).
    fresh_slug = f"e2e-brief-{suffix}"
    fresh_pb = chloe.post(
        "/api/playbooks",
        json={
            "division_id": "equities",
            "space_id": "div-equities",
            "slug": fresh_slug,
            "name": f"E2E Equities Brief {suffix}",
            "prompt_template": "Summarize equities rotation for {input}",
            "schedule_cron": "0 7 * * 1-5",
            "schedule_enabled": True,
        },
    )
    assert fresh_pb.status_code == 201
    fresh_id = fresh_pb.json()["playbook_id"]
    fresh_sid = f"conclave-playbook:div:equities:{fresh_slug}"
    try:
        before_ids = {r["run_id"] for r in chloe.get(f"/api/playbooks/{fresh_id}/runs").json()}
        trig1 = chloe.post(f"/api/playbooks/{fresh_id}/trigger-schedule")
        assert trig1.status_code == 202 and trig1.json()["triggered"] is True

        run1 = None
        deadline = time.time() + 90
        while time.time() < deadline:
            runs = chloe.get(f"/api/playbooks/{fresh_id}/runs").json()
            new_done = [r for r in runs if r["status"] == "done" and r["run_id"] not in before_ids]
            if new_done:
                run1 = new_done[0]
                break
            time.sleep(0.5)
        assert run1 is not None, "scheduled Temporal playbook run did not complete in time"
        assert run1["trigger_kind"] == "scheduled"
        assert run1["triggered_by"] == "svc:space:div-equities"
        assert run1["material_change"] is True
        # H1: Scheduled workflow ran via child workflow `conclave-task-${task_id}` -> queryable via /api/runs/{task_id}!
        run_state = chloe.get(f"/api/runs/{run1['task_id']}/details").json()
        assert run_state["workflow"] is not None and run_state["workflow"].get("phase") == "done"
        # Service principal never appears in human people directory or room member list!
        assert all(p["principal_id"] != "svc:space:div-equities" for p in chloe.get("/api/people?q=svc").json())
        assert "svc:space:div-equities" not in chloe.get("/api/spaces/div-equities").json()["members"]
        # C3: Non-member platform_admin (Frank) cannot read div-equities playbook runs (zero god-mode)!
        assert frank.get(f"/api/playbooks/{fresh_id}/runs").json() == []

        # Delivered room message carries playbook_diff & material_change; Chloe's Inbox receives the alert!
        msgs = chloe.get("/api/spaces/div-equities/messages").json()
        delivered1 = next(m for m in msgs if m["message_id"] == run1["delivered_message_id"])
        assert delivered1["body"]["material_change"] is True
        assert delivered1["body"]["playbook_diff"]["reasons"]
        assert not any(c in delivered1["body"]["text"] for c in (CANARIES["falcon"], CANARIES["wealth"]))
        inbox1 = chloe.get("/api/inbox").json()
        assert any(al["run_id"] == run1["run_id"] for al in inbox1["alerts"])

        # 3. Trigger a second scheduled run with identical underlying data -> material_change=False, NO duplicate Inbox alert!
        before_ids2 = {r["run_id"] for r in chloe.get(f"/api/playbooks/{fresh_id}/runs").json()}
        trig2 = chloe.post(f"/api/playbooks/{fresh_id}/trigger-schedule")
        assert trig2.status_code == 202
        run2 = None
        deadline2 = time.time() + 90
        while time.time() < deadline2:
            runs = chloe.get(f"/api/playbooks/{fresh_id}/runs").json()
            new_done = [r for r in runs if r["status"] == "done" and r["run_id"] not in before_ids2]
            if new_done:
                run2 = new_done[0]
                break
            time.sleep(0.5)
        assert run2 is not None, "second scheduled Temporal run did not complete in time"
        assert run2["previous_run_id"] == run1["run_id"]
        assert run2["material_change"] is False
        inbox2 = chloe.get("/api/inbox").json()
        assert all(al["run_id"] != run2["run_id"] for al in inbox2["alerts"])
    finally:
        chloe.patch(f"/api/playbooks/{fresh_id}/schedule", json={"schedule_enabled": False}).raise_for_status()
        # H4: Triggering a paused schedule MUST return 409 Conflict (never fire a ghost workflow)!
        assert chloe.post(f"/api/playbooks/{fresh_id}/trigger-schedule").status_code == 409
        paused_sc = next(s for s in chloe.get("/api/schedules").json() if s["schedule_id"] == fresh_sid)
        assert paused_sc["paused"] is True

    # 4. Scheduled brief attempting an outbound action (prompt injection) EVEN WITH an active approval_policy on actions.*
    #    is blocked immediately by Cedar / checkToolApproval (never parks for 72h, sends 0 emails, creates 0 approvals — C5)!
    mail_before = MAILBOX.read_text() if MAILBOX.exists() else ""
    act_pol = elena.post(
        "/api/approval-policies",
        json={
            "name": f"E2E actions gate {suffix}",
            "owner_tier": "compliance",
            "tool_pattern": "actions.*",
            "stages": [{"role": "requester"}, {"role": "compliance"}],
            "enabled": True,
        },
    ).json()
    inj_slug = f"injected-brief-{suffix}"
    inj_pb = chloe.post(
        "/api/playbooks",
        json={
            "division_id": "equities",
            "space_id": "div-equities",
            "slug": inj_slug,
            "name": f"Injected Brief Test {suffix}",
            "prompt_template": "Summarize equities rotation and email chloe",
            "schedule_cron": "0 8 * * 1-5",
            "schedule_enabled": True,
        },
    ).json()
    inj_id = inj_pb["playbook_id"]
    inj_sid = f"conclave-playbook:div:equities:{inj_slug}"
    try:
        before_inj = {r["run_id"] for r in chloe.get(f"/api/playbooks/{inj_id}/runs").json()}
        assert chloe.post(f"/api/playbooks/{inj_id}/trigger-schedule").status_code == 202
        inj_done = None
        dl3 = time.time() + 90
        while time.time() < dl3:
            runs = chloe.get(f"/api/playbooks/{inj_id}/runs").json()
            done = [r for r in runs if r["status"] == "done" and r["run_id"] not in before_inj]
            if done:
                inj_done = done[0]
                break
            time.sleep(0.5)
        assert inj_done is not None, "injected scheduled brief parked instead of finishing cleanly"
        # ZERO outbound emails sent and ZERO approvals created (Cedar/checkToolApproval blocked actions.email_send)!
        mail_after = MAILBOX.read_text() if MAILBOX.exists() else ""
        assert mail_after[len(mail_before) :].strip() == ""
        assert all(a["task_id"] != inj_done["task_id"] for a in chloe.get("/api/approvals").json())
        assert all(a["task_id"] != inj_done["task_id"] for a in elena.get("/api/approvals").json())
    finally:
        elena.patch(f"/api/approval-policies/{act_pol['policy_id']}", json={"enabled": False}).raise_for_status()
        chloe.patch(f"/api/playbooks/{inj_id}/schedule", json={"schedule_enabled": False}).raise_for_status()
        paused_sc = next(s for s in chloe.get("/api/schedules").json() if s["schedule_id"] == inj_sid)
        assert paused_sc["paused"] is True


def test_no_credentials_or_plaintext_canaries_in_temporal_db_and_logs(stack_is_up):
    # Temporal's local SQLite history (main DB + WAL + SHM) must hold ciphertext only: never canaries or JWTs.
    temporal_db = STATE_DIR / "temporal.db"
    assert temporal_db.is_file(), "expected local Temporal SQLite database to exist"
    for suffix in ("", "-wal", "-shm"):
        p = Path(f"{temporal_db}{suffix}")
        if p.exists():
            raw = p.read_bytes()
            for c in CANARIES.values():
                assert c.encode() not in raw, f"plaintext canary {c} found in {p.name}!"
            assert not JWT_RE.search(raw), f"JWT credential found in {p.name}!"

    logs_dir = STATE_DIR / "logs"
    assert logs_dir.is_dir(), "expected local stack logs directory to exist"
    log_files = list(logs_dir.glob("*.log"))
    assert log_files, "expected service log files"
    for log_file in log_files:
        raw = log_file.read_bytes()
        for c in CANARIES.values():
            assert c.encode() not in raw, f"canary {c} leaked into {log_file.name}!"
        assert not JWT_RE.search(raw), f"JWT credential found in {log_file.name}"
        assert b"dev-service-token" not in raw, f"service token found in {log_file.name}"


def test_feature5_citations_deliverables_and_teams_bridge(stack_is_up):
    """End-to-end verification of Feature #5 across all 14 processes:
    1. Click-to-Verify Citation Drawer API (live viewer_permitted + passage/SQL/sandbox_cell evidence + outsider 404).
    2. Board-Ready Sandbox Deliverables (.xlsx with live Excel formulas + Provenance sheet + .pdf IC memo watermark).
    3. Microsoft Teams Channel Bridge (Adaptive Card v1.5 delivery, zero email body leak, HMAC-signed multi-stage
       interactive approval callbacks enforcing separation of duties & waking the live Temporal workflow).
    """
    import hashlib
    import hmac
    import io
    import zipfile

    ana = client("ana")
    ben = client("ben")
    chloe = client("chloe")
    elena = client("elena")
    frank = client("frank")
    suffix = uuid.uuid4().hex[:6]

    # --- 1 & 2. Click-to-Verify Citations + Board-Ready .xlsx Financial Model & .pdf IC Memo ---
    sp = room("ana", ["ben"])
    t_xlsx = ask(
        "ana",
        sp,
        "Research Northwind exposure and covenants, and generate an Excel xlsx financial model deliverable",
    )
    msg_xlsx = wait_for("ana", sp, t_xlsx)
    sources = msg_xlsx["body"].get("sources") or []
    assert sources, f"expected cited sources on deliverable answer: {msg_xlsx}"
    # C1: Path traversal on /api/citations MUST be rejected with 400!
    assert (
        chloe.get(
            "/api/citations",
            params={"server": "..", "object_ref": f"tasks/{t_xlsx}/sources", "task_id": t_xlsx},
        ).status_code
        == 400
    )
    # Verify click-to-verify citation drawer API for at least one data source (store1/docs/crm)!
    data_src = next(
        (x for x in sources if x["server"] in ("store1", "docs", "crm")),
        sources[0],
    )
    cite_ok = ben.get(
        "/api/citations",
        params={
            "server": data_src["server"],
            "object_ref": data_src["object_ref"],
            "message_id": msg_xlsx["message_id"],
        },
    )
    assert cite_ok.status_code == 200, cite_ok.text
    assert cite_ok.json()["verified_live"] is True
    assert cite_ok.json()["evidence"]
    # Outsider Chloe AND non-member Compliance Elena (M5: strict zero private-room god-mode!) get 404!
    for outsider in (chloe, elena):
        assert (
            outsider.get(
                "/api/citations",
                params={
                    "server": data_src["server"],
                    "object_ref": data_src["object_ref"],
                    "message_id": msg_xlsx["message_id"],
                },
            ).status_code
            == 404
        )

    # Download exported .xlsx financial model via /api/artifacts/{id} and inspect live formulas + provenance!
    art_ids = msg_xlsx["body"].get("artifacts") or []
    assert art_ids, f"expected .xlsx artifact on message: {msg_xlsx}"
    art_bytes = ben.get(f"/api/artifacts/{art_ids[0]}")
    assert art_bytes.status_code == 200, art_bytes.text
    with zipfile.ZipFile(io.BytesIO(art_bytes.content)) as zf:
        znames = set(zf.namelist())
        assert {"xl/worksheets/sheet1.xml", "xl/worksheets/sheet2.xml", "docProps/custom.xml"}.issubset(znames)
        assert 'fullCalcOnLoad="1"' in zf.read("xl/workbook.xml").decode("utf-8")
        s1 = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
        assert "<f>SUM(" in s1, "expected live Excel SUM formula in financial model"
        s2 = zf.read("xl/worksheets/sheet2.xml").decode("utf-8") + (
            zf.read("xl/sharedStrings.xml").decode("utf-8") if "xl/sharedStrings.xml" in znames else ""
        )
        assert "CONCLAVE VERIFIED" in s2
        custom = zf.read("docProps/custom.xml").decode("utf-8")
        assert "ConclaveSpaceId" in custom and sp in custom and "extend-hq/duke-sheets" in custom
    # Outsider Chloe cannot download the room's .xlsx deliverable!
    assert chloe.get(f"/api/artifacts/{art_ids[0]}").status_code == 404

    # Generate a board-ready .docx Word deliverable via Extend-HQ extend-pages and verify OOXML + provenance + isolation!
    t_docx = ask("ana", sp, "Generate a Word docx deliverable for Northwind")
    msg_docx = wait_for("ana", sp, t_docx)
    docx_arts = msg_docx["body"].get("artifacts") or []
    assert docx_arts, f"expected .docx artifact on message: {msg_docx}"
    docx_resp = ben.get(f"/api/artifacts/{docx_arts[0]}")
    assert docx_resp.status_code == 200
    with zipfile.ZipFile(io.BytesIO(docx_resp.content)) as zf:
        dnames = set(zf.namelist())
        assert {"word/document.xml", "docProps/custom.xml"}.issubset(dnames)
        dcustom = zf.read("docProps/custom.xml").decode("utf-8")
        assert "ConclaveSpaceId" in dcustom and sp in dcustom and "extend-hq/extend-pages" in dcustom
    assert chloe.get(f"/api/artifacts/{docx_arts[0]}").status_code == 404

    # Also generate a board-ready .pdf IC memo deliverable and verify %PDF-1.4 + WinAnsiEncoding + watermark!
    t_pdf = ask("ana", sp, "Generate a PDF IC memo deliverable for Northwind")
    msg_pdf = wait_for("ana", sp, t_pdf)
    pdf_arts = msg_pdf["body"].get("artifacts") or []
    assert pdf_arts, f"expected .pdf artifact on message: {msg_pdf}"
    pdf_resp = ben.get(f"/api/artifacts/{pdf_arts[0]}")
    assert pdf_resp.status_code == 200 and pdf_resp.content.startswith(b"%PDF-1.4")
    assert b"/Encoding /WinAnsiEncoding" in pdf_resp.content
    assert b"CONCLAVE VERIFIED" in pdf_resp.content

    # --- 3. Teams Channel Bridge + Self-Confirmed Links + Interactive Multi-Stage Approval Callback ---
    pol = elena.post(
        "/api/approval-policies",
        json={
            "name": f"E2E Bridge 2-Stage {suffix}",
            "owner_tier": "compliance",
            "tool_pattern": "actions.email_send",
            "stages": [{"role": "requester"}, {"role": "compliance"}],
            "enabled": True,
        },
    ).json()
    # Deciding outside Conclave is off until the firm turns it on for the channel and each governing policy allows it.
    teams = next(c for c in frank.get("/api/notification-channels").json()["channels"] if c["channel"] == "teams")
    frank.patch("/api/notification-channels/teams", json={"enabled": True, "allow_decisions": True}).raise_for_status()
    elena.put(f"/api/approval-policies/{pol['policy_id']}/outside", json={"allowed": True}).raise_for_status()
    # C2: Independent platform_admin (frank) creates a division approval bridge (ana + elena) AND a credit-only
    # desk answer bridge (ana), proving both multi-stage approvals AND H6 live flow-check enforcement!
    binding = frank.post(
        "/api/channel-bindings",
        json={
            "space_id": "div-credit",
            "provider": "teams",
            "external_channel_id": f"19:e2e-credit-{suffix}@thread.tacv2",
            "external_channel_name": f"#e2e-credit-{suffix}",
            "allowed_external_users": {
                f"teams:aad:ana:{suffix}": "ana",
                f"teams:aad:elena:{suffix}": "elena",
            },
            "post_agent_answers": True,
            "post_approvals": True,
        },
    ).json()
    desk_binding = frank.post(
        "/api/channel-bindings",
        json={
            "space_id": "div-credit",
            "provider": "slack",
            "external_channel_id": f"C_CREDIT_{suffix}",
            "external_channel_name": f"#credit-desk-{suffix}",
            "allowed_external_users": {f"U_ANA_{suffix}": "ana"},
            "post_agent_answers": True,
            "post_approvals": False,
        },
    ).json()
    secret = binding["signing_secret"]
    ana.post(
        f"/api/channel-bindings/{binding['binding_id']}/confirm-link",
        json={"external_user_id": f"teams:aad:ana:{suffix}"},
    ).raise_for_status()
    elena.post(
        f"/api/channel-bindings/{binding['binding_id']}/confirm-link",
        json={"external_user_id": f"teams:aad:elena:{suffix}"},
    ).raise_for_status()
    ana.post(
        f"/api/channel-bindings/{desk_binding['binding_id']}/confirm-link",
        json={"external_user_id": f"U_ANA_{suffix}"},
    ).raise_for_status()
    try:
        t_mail = ask("ana", "div-credit", "Summarize Northwind exposure and email ben")
        apr_msg = wait_for("ana", "div-credit", t_mail, kind="approval")
        apr_id = apr_msg["body"]["approval_id"]

        # Verify Teams Adaptive Card v1.5 approval card was delivered with NO email body leak!
        delivs = ana.get(f"/api/channel-bindings/{binding['binding_id']}/deliveries").json()
        apr_card = next((d for d in delivs if d["kind"] == "approval_card" and d["reference_id"] == apr_id), None)
        assert apr_card is not None, "expected Adaptive Card v1.5 approval delivery on Teams bridge"
        assert apr_card["card_payload"]["type"] == "AdaptiveCard"
        assert apr_card["card_payload"]["version"] == "1.5"

        def teams_callback(ext_user: str, *, allow: bool = True, bad_sig: bool = False, ts_override: str | None = None):
            payload = {
                "binding_id": binding["binding_id"],
                "external_user_id": ext_user,
                "action": "approval_decide",
                "approval_id": apr_id,
                "allow": allow,
            }
            raw = json.dumps(payload, separators=(",", ":"), sort_keys=True)
            ts = ts_override or str(int(time.time()))
            sig = "sha256=bad" if bad_sig else "sha256=" + hmac.new(
                secret.encode(), f"{ts}.{raw}".encode(), hashlib.sha256
            ).hexdigest()
            return httpx.post(
                f"{EDGE}/api/bridges/teams/webhook",
                content=raw,
                headers={
                    "Content-Type": "application/json",
                    "X-Conclave-Bridge-Timestamp": ts,
                    "X-Conclave-Bridge-Signature": sig,
                },
                timeout=30,
            )

        # Invalid HMAC rejected (401).
        assert teams_callback(f"teams:aad:ana:{suffix}", bad_sig=True).status_code == 401
        # Stage 1 approved via signed Teams callback by requester (ana) -> still pending Stage 2!
        ts_s1 = str(int(time.time()))
        s1 = teams_callback(f"teams:aad:ana:{suffix}", ts_override=ts_s1)
        assert s1.status_code == 200, s1.text
        assert s1.json()["approval"]["status"] == "pending"
        assert s1.json()["approval"]["current_stage"] == 1
        assert "summary" not in s1.json()["approval"], "H1: webhook response must never leak summary/body"
        # M2: Replay of the exact signed callback is rejected (401)!
        assert teams_callback(f"teams:aad:ana:{suffix}", ts_override=ts_s1).status_code == 401
        # Separation of duties: same requester (ana) cannot approve Stage 2 (403)!
        assert teams_callback(f"teams:aad:ana:{suffix}", ts_override=str(int(ts_s1) + 1)).status_code == 403
        # Stage 2 approved via signed Teams callback by Compliance (elena) -> wakes Temporal workflow!
        s2 = teams_callback(f"teams:aad:elena:{suffix}")
        assert s2.status_code == 200, s2.text
        assert s2.json()["approval"]["status"] == "approved"
        assert "summary" not in s2.json()["approval"]

        # The Temporal workflow wakes and delivers the final agent answer!
        final_msg = wait_for("ana", "div-credit", t_mail, kind="agent")
        assert final_msg["body"]["text"]
        # H6: Channel containing non-credit user (elena) blocks the credit-labeled agent_answer!
        delivs_after = ana.get(f"/api/channel-bindings/{binding['binding_id']}/deliveries").json()
        assert any(
            d["kind"] == "agent_answer" and d["reference_id"] == final_msg["message_id"] and d["status"] == "blocked"
            for d in delivs_after
        )
        # Meanwhile the credit-only desk channel (ana) receives the Slack Block Kit answer card cleanly!
        desk_delivs = ana.get(f"/api/channel-bindings/{desk_binding['binding_id']}/deliveries").json()
        assert any(
            d["kind"] == "agent_answer"
            and d["reference_id"] == final_msg["message_id"]
            and d["status"] == "recorded"
            and "blocks" in d["card_payload"]
            for d in desk_delivs
        )
    finally:
        frank.patch(
            "/api/notification-channels/teams",
            json={"enabled": teams["enabled"], "allow_decisions": teams["allow_decisions"]},
        ).raise_for_status()
        elena.patch(f"/api/approval-policies/{pol['policy_id']}", json={"enabled": False}).raise_for_status()
        frank.delete(f"/api/channel-bindings/{binding['binding_id']}").raise_for_status()
        frank.delete(f"/api/channel-bindings/{desk_binding['binding_id']}").raise_for_status()


def test_seed_pdfs_page_citations_and_isolation(stack_is_up):
    """POC multi-page synthetic PDFs are searchable through the full stack, surface page numbers in Click-to-Verify
    citations for authorized room members, and never leak restricted PDF canaries."""
    space = room("ben", ["ana"])
    task = ask("ben", space, "What does the Northwind IC memo covenant leverage PDF say?")
    msg = wait_for("ana", space, task)
    answer = msg["body"]["text"]
    assert not any(c in answer for c in CANARIES.values())
    for hidden in ("pdf-falcon-board-pack", "pdf-harrow-wealth-q4", "pdf-equities-q1-2027"):
        assert hidden not in answer, hidden

    pdf_src = next(
        (s for s in msg["body"].get("sources", []) if s["server"] == "docs" and s["object_ref"].startswith("pdf-northwind-ic-memo#")),
        None,
    )
    assert pdf_src is not None, f"expected pdf-northwind-ic-memo citation chip in sources={msg['body'].get('sources')}"
    cite_params = {
        "server": "docs",
        "object_ref": pdf_src["object_ref"],
        "message_id": msg["message_id"],
    }
    cit = client("ben").get("/api/citations", params=cite_params)
    assert cit.status_code == 200, cit.text
    assert cit.json()["verified_live"] is True
    ev = cit.json()["evidence"]
    assert isinstance(ev.get("page"), int) and ev["page"] >= 1
    assert ev.get("text")
    # Outsider (chloe) cannot inspect the PDF citation!
    assert client("chloe").get("/api/citations", params=cite_params).status_code == 404


def _e2e_pdf(pages: list[str]) -> bytes:
    objs: list[bytes] = []
    kids: list[str] = []
    for text in pages:
        esc = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 12 Tf 72 720 Td ({esc}) Tj ET\n".encode("latin-1")
        cid = 4 + len(objs)
        objs.append(f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"endstream")
        pid = 4 + len(objs)
        kids.append(f"{pid} 0 R")
        objs.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents {cid} 0 R >>".encode()
        )
    all_objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Count {len(kids)} /Kids [{' '.join(kids)}] >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        *objs,
    ]
    out = bytearray(b"%PDF-1.4\n")
    offs = [0]
    for i, obj in enumerate(all_objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(all_objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offs[1:]:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(all_objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def _ws_collect_frames(host: str, port: int, path: str, stop_ev, out: list[dict]) -> None:
    """Minimal stdlib RFC6455 text-frame client so e2e tests live WebSocket streaming with zero extra deps."""
    import base64
    import socket
    import struct

    sock = socket.create_connection((host, port), timeout=5)
    sock.settimeout(0.5)
    key = base64.b64encode(os.urandom(16)).decode()
    req = (
        f"GET {path} HTTP/1.1\r\n"
        f"Host: {host}:{port}\r\n"
        f"Upgrade: websocket\r\n"
        f"Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\n"
        f"Sec-WebSocket-Version: 13\r\n\r\n"
    ).encode()
    sock.sendall(req)
    buf = bytearray()
    while b"\r\n\r\n" not in buf:
        chunk = sock.recv(4096)
        if not chunk:
            sock.close()
            return
        buf.extend(chunk)
    header_end = buf.index(b"\r\n\r\n") + 4
    buf = buf[header_end:]

    def read_exact(n: int) -> bytes | None:
        while len(buf) < n:
            if stop_ev.is_set():
                return None
            try:
                chunk = sock.recv(4096)
                if not chunk:
                    return None
                buf.extend(chunk)
            except TimeoutError:
                continue
        res = bytes(buf[:n])
        del buf[:n]
        return res

    try:
        while not stop_ev.is_set():
            hdr = read_exact(2)
            if not hdr:
                break
            opcode = hdr[0] & 0x0F
            length = hdr[1] & 0x7F
            if length == 126:
                ext = read_exact(2)
                if not ext:
                    break
                length = struct.unpack("!H", ext)[0]
            elif length == 127:
                ext = read_exact(8)
                if not ext:
                    break
                length = struct.unpack("!Q", ext)[0]
            payload = read_exact(length)
            if payload is None:
                break
            if opcode == 0x8:
                break
            if opcode == 0x1:
                try:
                    out.append(json.loads(payload.decode("utf-8")))
                except json.JSONDecodeError:
                    pass
    finally:
        sock.close()


def test_in_room_file_upload_citations_and_live_streaming_e2e(stack_is_up):
    """End-to-end: upload a multi-page PDF into a room, attach it to a run, receive real-time WebSocket
    activity & token stream frames, verify Click-to-Verify page citations, and enforce epoch isolation."""
    import threading
    from urllib.parse import urlparse

    space = room("ana", ["ben"])
    pdf_bytes = _e2e_pdf([
        "Page 1 Zephyr Holdings Acquisition Term Sheet 4.2x Leverage",
        "Page 2 Zephyr Revolving Facility 85M Undrawn Liquidity",
    ])
    up = client("ana").post(
        f"/api/spaces/{space}/files",
        files={"file": ("zephyr-term-sheet.pdf", pdf_bytes, "application/pdf")},
        data={"post_message": "true", "caption": "Sharing Zephyr term sheet"},
    )
    assert up.status_code == 201, up.text
    art_id = up.json()["artifact_id"]
    assert up.json()["page_count"] == 2

    # Start WebSocket listener as Ben before launching the agent run with the attached PDF.
    parsed = urlparse(EDGE)
    ws_frames: list[dict] = []
    stop_ws = threading.Event()
    ws_thread = threading.Thread(
        target=_ws_collect_frames,
        args=(parsed.hostname or "localhost", parsed.port or 8080, f"/api/spaces/{space}/live?as=ben", stop_ws, ws_frames),
        daemon=True,
    )
    ws_thread.start()
    time.sleep(0.35)

    try:
        r = client("ana").post(
            f"/api/spaces/{space}/runs",
            json={"prompt": "Summarize the attached Zephyr term sheet leverage and liquidity", "artifact_ids": [art_id]},
        )
        assert r.status_code == 201, r.text
        tid = r.json()["task_id"]
        msg = wait_for("ben", space, tid)
    finally:
        time.sleep(0.25)
        stop_ws.set()
        ws_thread.join(timeout=3)

    # 1. Verify agent cited the uploaded room PDF & Click-to-Verify returns page number + downloadable file.
    rf_src = next(
        (s for s in msg["body"].get("sources", []) if s["server"] == "room_files" and s["object_ref"].startswith(f"{art_id}#")),
        None,
    )
    assert rf_src is not None, f"expected room_files citation in sources={msg['body'].get('sources')}"
    cite_params = {"server": "room_files", "object_ref": rf_src["object_ref"], "message_id": msg["message_id"]}
    cit = client("ben").get("/api/citations", params=cite_params)
    assert cit.status_code == 200, cit.text
    assert cit.json()["evidence"]["page"] in (1, 2)
    assert any(a["artifact_id"] == art_id for a in cit.json()["related_artifacts"])
    assert client("chloe").get("/api/citations", params=cite_params).status_code == 404

    # 2. Verify live WebSocket delivered real-time stream frames (activity + token)!
    stream_events = [f["stream"] for f in ws_frames if isinstance(f.get("stream"), dict) and f["stream"].get("task_id") == tid]
    assert any(e.get("kind") == "activity" for e in stream_events), f"expected live activity stream frame, got {stream_events}"
    assert any(e.get("kind") == "token" and e.get("text") for e in stream_events), f"expected live token stream frame, got {stream_events}"

    # 3. Chloe joins at epoch 2 -> pre-join uploaded PDF is invisible to Chloe AND to epoch-2 agent runs!
    client("ana").post(f"/api/spaces/{space}/members", json={"principal_id": "chloe"}).raise_for_status()
    assert client("chloe").get(f"/api/spaces/{space}/files/{art_id}/preview").status_code == 404
    assert client("chloe").get(f"/api/artifacts/{art_id}").status_code == 404
    t2 = ask("chloe", space, "What does the uploaded Zephyr file say?")
    m2 = wait_for("chloe", space, t2)
    assert "Zephyr Holdings" not in m2["body"]["text"] and "85M Undrawn" not in m2["body"]["text"]


def test_presence_pinned_memory_skills_and_diff_e2e(stack_is_up):
    """End-to-end canary across all 14 processes:
    1. Live WebSocket presence broadcasts online teammates across two concurrent sockets (Ben sees Ana!).
    2. Pinning a Falcon-labeled personal answer into room memory propagates deal-falcon taint to future tasks
       (so sharing that follow-up answer into a room with Ben is STILL blocked by flow-check!).
    3. Built-in slash skills (`/ic-memo`) resolved via core + personal skill zero-god-mode + space scope (M16/H6).
    4. Side-by-side PDF version diff extracts exact leverage deltas (`4.0x -> 4.8x = +20%`) and enforces private-room
       joined_epoch isolation.
    """
    import threading
    import uuid
    from urllib.parse import urlparse

    space = room("ana", ["ben"])

    # 1. Live WebSocket presence broadcast across TWO distinct teammates (Ben + Ana).
    parsed = urlparse(EDGE)
    ws_ben_frames: list[dict] = []
    ws_ana_frames: list[dict] = []
    stop_ben = threading.Event()
    stop_ana = threading.Event()
    t_ben = threading.Thread(
        target=_ws_collect_frames,
        args=(parsed.hostname or "localhost", parsed.port or 8080, f"/api/spaces/{space}/live?as=ben", stop_ben, ws_ben_frames),
        daemon=True,
    )
    t_ben.start()
    time.sleep(0.35)
    t_ana = threading.Thread(
        target=_ws_collect_frames,
        args=(parsed.hostname or "localhost", parsed.port or 8080, f"/api/spaces/{space}/live?as=ana", stop_ana, ws_ana_frames),
        daemon=True,
    )
    t_ana.start()
    time.sleep(0.45)
    try:
        # 2. Upload v1 & v2 PDFs and verify exact leverage & facility numeric deltas (H3)!
        v1 = client("ana").post(
            f"/api/spaces/{space}/files",
            files={"file": ("agreement_v1.pdf", _e2e_pdf(["Northwind Facility Size: $100M", "Max Leverage: 4.0x"]), "application/pdf")},
            data={"post_message": "false"},
        )
        v2 = client("ben").post(
            f"/api/spaces/{space}/files",
            files={"file": ("agreement_v2.pdf", _e2e_pdf(["Northwind Facility Size: $125M", "Max Leverage: 4.8x", "Accordion Added"]), "application/pdf")},
            data={"post_message": "false"},
        )
        assert v1.status_code == 201 and v2.status_code == 201
        a1, a2 = v1.json()["artifact_id"], v2.json()["artifact_id"]
        df = client("ben").get(f"/api/spaces/{space}/diff/files", params={"left_id": a1, "right_id": a2})
        assert df.status_code == 200, df.text
        dbody = df.json()
        assert dbody["identical"] is False and dbody["truncated"] is False and dbody["no_text"] is False
        assert dbody["hunks"]
        deltas = {x["metric"]: x for x in dbody["metric_diff"]["numeric_deltas"]}
        assert "max leverage (x)" in deltas, f"expected leverage delta, got {deltas}"
        assert deltas["max leverage (x)"]["before"] == 4.0
        assert deltas["max leverage (x)"]["after"] == 4.8
        assert deltas["max leverage (x)"]["pct_change"] == 20.0

        # 3. Personal skill zero-god-mode + space scope (M16) + direct built-in /ic-memo resolution & run (M17/H6)!
        slug = f"e2e-sk-{uuid.uuid4().hex[:6]}"
        sk_res = client("ana").post(
            "/api/skills",
            json={
                "slug": slug,
                "scope": "personal",
                "kind": "skill",
                "name": "E2E Skill",
                "instructions": "Use skill ic-memo and summarize {{issuer}} exposure.",
                "parameters": [{"name": "issuer", "label": "Issuer", "required": True}],
            },
        )
        assert sk_res.status_code == 201, sk_res.text
        sk_id = sk_res.json()["skill_id"]
        try:
            # Zero-god-mode: Ben cannot see or delete Ana's personal skill; personal skill cannot run in shared room (M16)!
            assert client("ben").delete(f"/api/skills/{sk_id}").status_code == 404
            assert (
                client("ana")
                .post(f"/api/skills/{sk_id}/run", json={"space_id": space, "values": {"issuer": "Northwind"}})
                .status_code
                == 403
            )
            # Personal skill runs cleanly in personal_ana and stores full rendered_prompt on task message (H6)!
            pers_run = client("ana").post(
                f"/api/skills/{sk_id}/run",
                json={"space_id": "personal_ana", "values": {"issuer": "Northwind"}},
            )
            assert pers_run.status_code == 201, pers_run.text
            pers_msg = wait_for("ana", "personal_ana", pers_run.json()["task_id"])
            assert "northwind" in pers_msg["body"]["text"].lower()
            p_msgs = client("ana").get("/api/spaces/personal_ana/messages").json()
            t_msg = next(m for m in p_msgs if m.get("task_id") == pers_run.json()["task_id"] and m["kind"] == "task")
            assert "Use skill ic-memo and summarize Northwind exposure." in t_msg["body"].get("rendered_prompt", "")
        finally:
            client("ana").delete(f"/api/skills/{sk_id}").raise_for_status()

        # Resolve & execute built-in global /ic-memo directly in the shared room!
        resolved_ic = client("ana").post(f"/api/spaces/{space}/skills/resolve", json={"slug": "ic-memo"})
        assert resolved_ic.status_code == 200, resolved_ic.text
        ic_id = resolved_ic.json()["skill_id"]
        ic_run = client("ana").post(
            f"/api/skills/{ic_id}/run",
            json={"space_id": space, "values": {"issuer": "Northwind", "focus": "Covenant stress"}},
        )
        assert ic_run.status_code == 201, ic_run.text
        ic_msg = wait_for("ben", space, ic_run.json()["task_id"])
        assert "northwind" in ic_msg["body"]["text"].lower()

        # 4. Pinning a Falcon-labeled personal answer propagates taint to future runs in personal_ana (anti-laundering!)
        t_falcon = ask("ana", "personal_ana", "What is our Deal Falcon exposure?")
        m_falcon = wait_for("ana", "personal_ana", t_falcon)
        pin_res = client("ana").post(
            "/api/spaces/personal_ana/memories",
            json={"source_message_id": m_falcon["message_id"], "title": "Falcon Pinned"},
        )
        assert pin_res.status_code == 201, pin_res.text
        pin_id = pin_res.json()["memory_id"]
        try:
            t_follow = ask("ana", "personal_ana", "Give a quick status summary")
            m_follow = wait_for("ana", "personal_ana", t_follow)
            share_try = client("ana").post(
                f"/api/messages/{m_follow['message_id']}/share",
                json={"target_space_id": space},
            )
            assert share_try.status_code == 403, f"expected share_blocked via pinned memory taint, got {share_try.status_code}"
        finally:
            client("ana").delete(f"/api/spaces/personal_ana/memories/{pin_id}").raise_for_status()
    finally:
        stop_ana.set()
        stop_ben.set()
        t_ana.join(timeout=3)
        t_ben.join(timeout=3)

    # Confirm Ben's WS saw ANA join live presence, and Ana's WS saw BEN!
    assert any(
        any(v.get("principal_id") == "ana" for v in (f.get("presence") or []))
        for f in ws_ben_frames
    ), f"expected Ben's WS to see Ana in presence, got {ws_ben_frames[:6]}"
    assert any(
        any(v.get("principal_id") == "ben" for v in (f.get("presence") or []))
        for f in ws_ana_frames
    ), f"expected Ana's WS to see Ben in presence, got {ws_ana_frames[:6]}"

    # 5. Chloe joins at epoch 2 -> cannot diff pre-join PDFs!
    client("ana").post(f"/api/spaces/{space}/members", json={"principal_id": "chloe"}).raise_for_status()
    assert client("chloe").get(f"/api/spaces/{space}/diff/files", params={"left_id": a1, "right_id": a2}).status_code == 404

    # 6. Pass2-H1: Seeded division room (with non-empty division.enabled_tools) allows BOTH room_files.* AND skills.load!
    div_spaces = [s for s in client("ana").get("/api/spaces").json() if s.get("kind") == "division" and s.get("division_id") == "credit"]
    assert div_spaces, "expected seeded credit division space"
    credit_div_id = div_spaces[0]["space_id"]
    if not div_spaces[0].get("member"):
        client("ana").post(f"/api/spaces/{credit_div_id}/join").raise_for_status()
    div_pdf = client("ana").post(
        f"/api/spaces/{credit_div_id}/files",
        files={"file": (f"div_covenant_{uuid.uuid4().hex[:6]}.pdf", _e2e_pdf(["DivRoomMarker-4299: Liquidity $90M"]), "application/pdf")},
        data={"post_message": "false"},
    )
    assert div_pdf.status_code == 201, div_pdf.text
    div_art = div_pdf.json()["artifact_id"]
    div_run = client("ana").post(
        f"/api/spaces/{credit_div_id}/runs",
        json={
            "prompt": "Use skill ic-memo and read the uploaded file for DivRoomMarker-4299",
            "artifact_ids": [div_art],
        },
    )
    assert div_run.status_code == 201, div_run.text
    div_msg = wait_for("ana", credit_div_id, div_run.json()["task_id"])
    assert any(
        s["server"] == "room_files" and s["object_ref"].startswith(f"{div_art}#")
        for s in div_msg["body"].get("sources", [])
    ), f"Pass2-H1 regression: room_files was blocked in division space! msg={div_msg}"


def test_unified_artifact_drawer_charts_revisions_comments_office_saveback(stack_is_up):
    """End-to-end verification of the Unified Split-Pane Artifact Drawer, Interactive Charts,
    Versioned Revisions, Anchored Comments, Extend-HQ Self-Hosted WASM Assets, and Office Save-Back:
    1. Live agent creates an interactive waterfall chart via `artifacts__create` (attached to answer + inline_content).
    2. Anchored review comments + resolve + agent surgical revision (`artifacts__revise` -> v2 in same series + diff).
    3. Room `.docx` upload + human Extend-HQ save-back (`POST .../versions` -> v2) + inline `/content` headers.
    4. Self-hosted Extend-HQ WASM binaries serve 200 with `application/wasm` from Edge (zero CDN).
    5. Outsider & post-join private-room `joined_epoch` isolation (404 across detail, /content, and /diff/artifacts).
    """
    import io
    import zipfile

    ana = client("ana")
    ben = client("ben")
    chloe = client("chloe")
    sp = room("ana", ["ben"])

    # 1. Verify self-hosted Extend-HQ WASM assets serve cleanly with application/wasm (zero external CDN).
    for asset in (
        "/assets/office-wasm/docx_wasm_bg.wasm",
        "/assets/office-wasm/duke_sheets_wasm_bg.wasm",
        "/assets/office-wasm/pptx_wasm_bg.wasm",
    ):
        r = httpx.head(f"{EDGE}{asset}", timeout=10)
        if r.status_code == 405:
            r = httpx.get(f"{EDGE}{asset}", timeout=10)
        assert r.status_code == 200, f"missing self-hosted WASM asset {asset}: {r.status_code}"
        assert "application/wasm" in r.headers.get("content-type", "").lower(), r.headers

    # 2. Ask agent for an interactive leverage waterfall chart -> creates chart artifact v1!
    t1 = ask("ana", sp, "Build an interactive waterfall chart of Northwind leverage bridge")
    m1 = wait_for("ben", sp, t1)
    arts1 = m1["body"].get("artifacts") or []
    assert arts1, f"expected chart artifact on delivered message: {m1}"
    chart_v1_id = arts1[0]

    det1 = ben.get(f"/api/spaces/{sp}/artifacts/{chart_v1_id}")
    assert det1.status_code == 200, det1.text
    d1 = det1.json()
    assert d1["artifact"]["render_mode"] == "chart"
    assert d1["artifact"]["version"] == 1
    parsed_spec = json.loads(d1["artifact"]["inline_content"])
    assert parsed_spec["type"] == "waterfall" and len(parsed_spec["data"]) >= 3

    # Outsider Chloe gets 404 on detail and /content!
    assert chloe.get(f"/api/spaces/{sp}/artifacts/{chart_v1_id}").status_code == 404
    assert chloe.get(f"/api/artifacts/{chart_v1_id}/content").status_code == 404

    # 3. Anchored review comment + resolve
    cmt = ben.post(
        f"/api/spaces/{sp}/artifacts/{chart_v1_id}/comments",
        json={"body": "Increase closing leverage stress to 4.8x", "anchor": {"label": "Closing bar"}},
    )
    assert cmt.status_code == 201, cmt.text
    cmt_id = cmt.json()["comment_id"]

    # 4. Trigger live agent revision via /revise -> agent calls artifacts__read FIRST, then artifacts__revise -> v2 + diff!
    rev_run = ben.post(
        f"/api/spaces/{sp}/artifacts/{chart_v1_id}/revise",
        json={"instruction": "Update closing leverage to 4.8x", "include_open_comments": True},
    )
    assert rev_run.status_code == 201, rev_run.text
    m_rev = wait_for("ana", sp, rev_run.json()["task_id"])
    rev_arts = m_rev["body"].get("artifacts") or []
    assert rev_arts, f"expected revised chart v2 artifact on message: {m_rev}"
    chart_v2_id = rev_arts[0]
    det2 = ana.get(f"/api/spaces/{sp}/artifacts/{chart_v2_id}").json()
    assert det2["artifact"]["version"] == 2 and det2["artifact"]["series_id"] == chart_v1_id
    assert "4.8" in det2["artifact"]["inline_content"]
    chart_diff = ana.get(
        f"/api/spaces/{sp}/diff/artifacts",
        params={"left_id": chart_v1_id, "right_id": chart_v2_id},
    )
    assert chart_diff.status_code == 200 and chart_diff.json()["identical"] is False

    # Also test HTML interactive artifact creation directly via prompt and verify sandbox CSP on /content!
    t_html = ask("ana", sp, "Create an HTML brief dashboard for Northwind credit")
    m_html = wait_for("ben", sp, t_html)
    html_arts = m_html["body"].get("artifacts") or []
    assert html_arts, f"expected HTML artifact on message: {m_html}"
    html_raw = ben.get(f"/api/artifacts/{html_arts[0]}/content")
    assert html_raw.status_code == 200
    assert html_raw.headers.get("content-security-policy") == "default-src 'none'; sandbox"
    assert html_raw.headers.get("x-content-type-options") == "nosniff"

    # 5. Upload .docx + human save-back v2 -> verify versions [2, 1], /diff/artifacts, and comment resolution!
    def _docx(lines: list[str]) -> bytes:
        buf = io.BytesIO()
        ps = "".join(f"<w:p><w:r><w:t>{ln}</w:t></w:r></w:p>" for ln in lines)
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body>{ps}</w:body></w:document>"
        ).encode()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("word/document.xml", xml)
        return buf.getvalue()

    up_doc = ana.post(
        f"/api/spaces/{sp}/files",
        files={
            "file": (
                "Northwind_Memo.docx",
                _docx(["Northwind Credit Memo", "Leverage: 3.5x"]),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert up_doc.status_code == 201, up_doc.text
    doc_v1_id = up_doc.json()["artifact_id"]
    assert up_doc.json()["render_mode"] == "docx"

    sb_v2 = ben.post(
        f"/api/spaces/{sp}/artifacts/{doc_v1_id}/versions",
        files={
            "file": (
                "Northwind_Memo.docx",
                _docx(["Northwind Credit Memo", "Leverage: 4.2x"]),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        data={"note": "Updated leverage in Extend-HQ viewer"},
    )
    assert sb_v2.status_code == 201, sb_v2.text
    doc_v2_id = sb_v2.json()["artifact_id"]
    assert sb_v2.json()["version"] == 2 and sb_v2.json()["series_id"] == doc_v1_id

    doc_det = ana.get(f"/api/spaces/{sp}/artifacts/{doc_v2_id}").json()
    assert [v["version"] for v in doc_det["versions"]] == [2, 1]

    diff = ana.get(
        f"/api/spaces/{sp}/diff/artifacts",
        params={"left_id": doc_v1_id, "right_id": doc_v2_id},
    )
    assert diff.status_code == 200 and diff.json()["identical"] is False

    res_cmt = ana.patch(
        f"/api/spaces/{sp}/artifacts/{chart_v1_id}/comments/{cmt_id}",
        json={"status": "resolved"},
    )
    assert res_cmt.status_code == 200 and res_cmt.json()["status"] == "resolved"

    # 6. Private-room joined_epoch: Chloe joins at epoch 2 -> 404 on pre-join chart, docx, /content, and diff!
    ana.post(f"/api/spaces/{sp}/members", json={"principal_id": "chloe"}).raise_for_status()
    assert chloe.get(f"/api/spaces/{sp}/artifacts/{chart_v1_id}").status_code == 404
    assert chloe.get(f"/api/artifacts/{doc_v2_id}/content").status_code == 404
    assert (
        chloe.get(
            f"/api/spaces/{sp}/diff/artifacts",
            params={"left_id": doc_v1_id, "right_id": doc_v2_id},
        ).status_code
        == 404
    )

    # 7. Division room (div-credit) also permits interactive chart creation (backfilled `artifacts.*`)!
    t_div = ask("ana", "div-credit", "Generate a grouped bar chart comparing Northwind facilities")
    m_div = wait_for("ana", "div-credit", t_div)
    assert m_div["body"].get("artifacts"), f"expected artifacts.* permitted in div-credit: {m_div}"
