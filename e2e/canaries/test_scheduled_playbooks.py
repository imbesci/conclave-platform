from __future__ import annotations

import re
import time
import uuid
from pathlib import Path

from e2e.canaries.helpers import CANARIES, MAILBOX, SERVICE_TOKEN, STATE_DIR, client

JWT_RE = re.compile(rb"eyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{15,}")


def test_temporal_playbook_scheduler_readonly_identity_and_run_diff_alerts(stack_is_up):

    chloe = client("chloe")
    ana = client("ana")
    frank = client("frank")
    elena = client("elena")
    suffix = uuid.uuid4().hex[:8]

    chloe_pbs = chloe.get("/api/playbooks?division_id=equities").json()
    assert any(p["slug"] == "morning-brief" for p in chloe_pbs)

    morning_sid = "conclave-playbook:div:equities:morning-brief"
    chloe_scheds = chloe.get("/api/schedules").json()
    sc = next(s for s in chloe_scheds if s["schedule_id"] == morning_sid)
    assert sc["paused"] is False and sc["next_run_at"]
    assert all(s["schedule_id"] != morning_sid for s in ana.get("/api/schedules").json())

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
        run_state = chloe.get(f"/api/runs/{run1['task_id']}/details").json()
        assert run_state["workflow"] is not None and run_state["workflow"].get("phase") == "done"
        assert all(
            p["principal_id"] != "svc:space:div-equities" for p in chloe.get("/api/people?q=svc").json()
        )
        assert "svc:space:div-equities" not in chloe.get("/api/spaces/div-equities").json()["members"]
        assert frank.get(f"/api/playbooks/{fresh_id}/runs").json() == []

        msgs = chloe.get("/api/spaces/div-equities/messages").json()
        delivered1 = next(m for m in msgs if m["message_id"] == run1["delivered_message_id"])
        assert delivered1["body"]["material_change"] is True
        assert delivered1["body"]["playbook_diff"]["reasons"]
        assert not any(c in delivered1["body"]["text"] for c in (CANARIES["falcon"], CANARIES["wealth"]))
        inbox1 = chloe.get("/api/inbox").json()
        assert any(al["run_id"] == run1["run_id"] for al in inbox1["alerts"])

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
        chloe.patch(
            f"/api/playbooks/{fresh_id}/schedule", json={"schedule_enabled": False}
        ).raise_for_status()
        assert chloe.post(f"/api/playbooks/{fresh_id}/trigger-schedule").status_code == 409
        paused_sc = next(s for s in chloe.get("/api/schedules").json() if s["schedule_id"] == fresh_sid)
        assert paused_sc["paused"] is True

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
        mail_after = MAILBOX.read_text() if MAILBOX.exists() else ""
        assert mail_after[len(mail_before) :].strip() == ""
        assert all(a["task_id"] != inj_done["task_id"] for a in chloe.get("/api/approvals").json())
        assert all(a["task_id"] != inj_done["task_id"] for a in elena.get("/api/approvals").json())
    finally:
        elena.patch(
            f"/api/approval-policies/{act_pol['policy_id']}", json={"enabled": False}
        ).raise_for_status()
        chloe.patch(f"/api/playbooks/{inj_id}/schedule", json={"schedule_enabled": False}).raise_for_status()
        paused_sc = next(s for s in chloe.get("/api/schedules").json() if s["schedule_id"] == inj_sid)
        assert paused_sc["paused"] is True


def test_no_credentials_or_plaintext_canaries_in_temporal_db_and_logs(stack_is_up):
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
        assert SERVICE_TOKEN.encode() not in raw, f"service token found in {log_file.name}"
