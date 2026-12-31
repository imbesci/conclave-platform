from __future__ import annotations

import time
import uuid

from e2e.canaries.helpers import EDGE, _e2e_pdf, _ws_collect_frames, ask, client, room, wait_for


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
    from urllib.parse import urlparse

    space = room("ana", ["ben"])

    parsed = urlparse(EDGE)
    ws_ben_frames: list[dict] = []
    ws_ana_frames: list[dict] = []
    stop_ben = threading.Event()
    stop_ana = threading.Event()
    t_ben = threading.Thread(
        target=_ws_collect_frames,
        args=(
            parsed.hostname or "localhost",
            parsed.port or 8080,
            f"/api/spaces/{space}/live?as=ben",
            stop_ben,
            ws_ben_frames,
        ),
        daemon=True,
    )
    t_ben.start()
    time.sleep(0.35)
    t_ana = threading.Thread(
        target=_ws_collect_frames,
        args=(
            parsed.hostname or "localhost",
            parsed.port or 8080,
            f"/api/spaces/{space}/live?as=ana",
            stop_ana,
            ws_ana_frames,
        ),
        daemon=True,
    )
    t_ana.start()
    time.sleep(0.45)
    try:
        v1 = client("ana").post(
            f"/api/spaces/{space}/files",
            files={
                "file": (
                    "agreement_v1.pdf",
                    _e2e_pdf(["Northwind Facility Size: $100M", "Max Leverage: 4.0x"]),
                    "application/pdf",
                )
            },
            data={"post_message": "false"},
        )
        v2 = client("ben").post(
            f"/api/spaces/{space}/files",
            files={
                "file": (
                    "agreement_v2.pdf",
                    _e2e_pdf(["Northwind Facility Size: $125M", "Max Leverage: 4.8x", "Accordion Added"]),
                    "application/pdf",
                )
            },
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
            assert client("ben").delete(f"/api/skills/{sk_id}").status_code == 404
            assert (
                client("ana")
                .post(f"/api/skills/{sk_id}/run", json={"space_id": space, "values": {"issuer": "Northwind"}})
                .status_code
                == 403
            )
            pers_run = client("ana").post(
                f"/api/skills/{sk_id}/run",
                json={"space_id": "personal_ana", "values": {"issuer": "Northwind"}},
            )
            assert pers_run.status_code == 201, pers_run.text
            pers_msg = wait_for("ana", "personal_ana", pers_run.json()["task_id"])
            assert "northwind" in pers_msg["body"]["text"].lower()
            p_msgs = client("ana").get("/api/spaces/personal_ana/messages").json()
            t_msg = next(
                m for m in p_msgs if m.get("task_id") == pers_run.json()["task_id"] and m["kind"] == "task"
            )
            assert "Use skill ic-memo and summarize Northwind exposure." in t_msg["body"].get(
                "rendered_prompt", ""
            )
        finally:
            client("ana").delete(f"/api/skills/{sk_id}").raise_for_status()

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
            assert share_try.status_code == 403, (
                f"expected share_blocked via pinned memory taint, got {share_try.status_code}"
            )
        finally:
            client("ana").delete(f"/api/spaces/personal_ana/memories/{pin_id}").raise_for_status()
    finally:
        stop_ana.set()
        stop_ben.set()
        t_ana.join(timeout=3)
        t_ben.join(timeout=3)

    assert any(
        any(v.get("principal_id") == "ana" for v in (f.get("presence") or [])) for f in ws_ben_frames
    ), f"expected Ben's WS to see Ana in presence, got {ws_ben_frames[:6]}"
    assert any(
        any(v.get("principal_id") == "ben" for v in (f.get("presence") or [])) for f in ws_ana_frames
    ), f"expected Ana's WS to see Ben in presence, got {ws_ana_frames[:6]}"

    client("ana").post(f"/api/spaces/{space}/members", json={"principal_id": "chloe"}).raise_for_status()
    assert (
        client("chloe")
        .get(f"/api/spaces/{space}/diff/files", params={"left_id": a1, "right_id": a2})
        .status_code
        == 404
    )

    div_spaces = [
        s
        for s in client("ana").get("/api/spaces").json()
        if s.get("kind") == "division" and s.get("division_id") == "credit"
    ]
    assert div_spaces, "expected seeded credit division space"
    credit_div_id = div_spaces[0]["space_id"]
    if not div_spaces[0].get("member"):
        client("ana").post(f"/api/spaces/{credit_div_id}/join").raise_for_status()
    div_pdf = client("ana").post(
        f"/api/spaces/{credit_div_id}/files",
        files={
            "file": (
                f"div_covenant_{uuid.uuid4().hex[:6]}.pdf",
                _e2e_pdf(["DivRoomMarker-4299: Liquidity $90M"]),
                "application/pdf",
            )
        },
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
