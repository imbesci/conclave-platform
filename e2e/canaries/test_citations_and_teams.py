from __future__ import annotations

import json
import time
import uuid

import httpx

from e2e.canaries.helpers import EDGE, ask, client, room, wait_for


def test_citations_deliverables_and_teams_bridge(stack_is_up):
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

    sp = room("ana", ["ben"])
    t_xlsx = ask(
        "ana",
        sp,
        "Research Northwind exposure and covenants, and generate an Excel xlsx financial model deliverable",
    )
    msg_xlsx = wait_for("ana", sp, t_xlsx)
    sources = msg_xlsx["body"].get("sources") or []
    assert sources, f"expected cited sources on deliverable answer: {msg_xlsx}"
    assert (
        chloe.get(
            "/api/citations",
            params={"server": "..", "object_ref": f"tasks/{t_xlsx}/sources", "task_id": t_xlsx},
        ).status_code
        == 400
    )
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

    art_ids = msg_xlsx["body"].get("artifacts") or []
    assert art_ids, f"expected .xlsx artifact on message: {msg_xlsx}"
    art_bytes = ben.get(f"/api/artifacts/{art_ids[0]}")
    assert art_bytes.status_code == 200, art_bytes.text
    with zipfile.ZipFile(io.BytesIO(art_bytes.content)) as zf:
        znames = set(zf.namelist())
        assert {"xl/worksheets/sheet1.xml", "xl/worksheets/sheet2.xml", "docProps/custom.xml"}.issubset(
            znames
        )
        assert 'fullCalcOnLoad="1"' in zf.read("xl/workbook.xml").decode("utf-8")
        s1 = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
        assert "<f>SUM(" in s1, "expected live Excel SUM formula in financial model"
        s2 = zf.read("xl/worksheets/sheet2.xml").decode("utf-8") + (
            zf.read("xl/sharedStrings.xml").decode("utf-8") if "xl/sharedStrings.xml" in znames else ""
        )
        assert "CONCLAVE VERIFIED" in s2
        custom = zf.read("docProps/custom.xml").decode("utf-8")
        assert "ConclaveSpaceId" in custom and sp in custom and "extend-hq/duke-sheets" in custom
    assert chloe.get(f"/api/artifacts/{art_ids[0]}").status_code == 404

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

    t_pdf = ask("ana", sp, "Generate a PDF IC memo deliverable for Northwind")
    msg_pdf = wait_for("ana", sp, t_pdf)
    pdf_arts = msg_pdf["body"].get("artifacts") or []
    assert pdf_arts, f"expected .pdf artifact on message: {msg_pdf}"
    pdf_resp = ben.get(f"/api/artifacts/{pdf_arts[0]}")
    assert pdf_resp.status_code == 200 and pdf_resp.content.startswith(b"%PDF-1.4")
    assert b"/Encoding /WinAnsiEncoding" in pdf_resp.content
    assert b"CONCLAVE VERIFIED" in pdf_resp.content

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
    teams = next(
        c for c in frank.get("/api/notification-channels").json()["channels"] if c["channel"] == "teams"
    )
    frank.patch(
        "/api/notification-channels/teams", json={"enabled": True, "allow_decisions": True}
    ).raise_for_status()
    elena.put(f"/api/approval-policies/{pol['policy_id']}/outside", json={"allowed": True}).raise_for_status()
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
            "provider": "teams",
            "external_channel_id": f"19:e2e-desk-{suffix}@thread.tacv2",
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

        delivs = ana.get(f"/api/channel-bindings/{binding['binding_id']}/deliveries").json()
        apr_card = next(
            (d for d in delivs if d["kind"] == "approval_card" and d["reference_id"] == apr_id), None
        )
        assert apr_card is not None, "expected Adaptive Card v1.5 approval delivery on Teams bridge"
        assert apr_card["card_payload"]["type"] == "AdaptiveCard"
        assert apr_card["card_payload"]["version"] == "1.5"

        def teams_callback(
            ext_user: str, *, allow: bool = True, bad_sig: bool = False, ts_override: str | None = None
        ):
            payload = {
                "binding_id": binding["binding_id"],
                "external_user_id": ext_user,
                "action": "approval_decide",
                "approval_id": apr_id,
                "allow": allow,
            }
            raw = json.dumps(payload, separators=(",", ":"), sort_keys=True)
            ts = ts_override or str(int(time.time()))
            sig = (
                "sha256=bad"
                if bad_sig
                else "sha256=" + hmac.new(secret.encode(), f"{ts}.{raw}".encode(), hashlib.sha256).hexdigest()
            )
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

        assert teams_callback(f"teams:aad:ana:{suffix}", bad_sig=True).status_code == 401
        ts_s1 = str(int(time.time()))
        s1 = teams_callback(f"teams:aad:ana:{suffix}", ts_override=ts_s1)
        assert s1.status_code == 200, s1.text
        assert s1.json()["approval"]["status"] == "pending"
        assert s1.json()["approval"]["current_stage"] == 1
        assert "summary" not in s1.json()["approval"], "H1: webhook response must never leak summary/body"
        assert teams_callback(f"teams:aad:ana:{suffix}", ts_override=ts_s1).status_code == 401
        assert teams_callback(f"teams:aad:ana:{suffix}", ts_override=str(int(ts_s1) + 1)).status_code == 403
        s2 = teams_callback(f"teams:aad:elena:{suffix}")
        assert s2.status_code == 200, s2.text
        assert s2.json()["approval"]["status"] == "approved"
        assert "summary" not in s2.json()["approval"]

        final_msg = wait_for("ana", "div-credit", t_mail, kind="agent")
        assert final_msg["body"]["text"]
        delivs_after = ana.get(f"/api/channel-bindings/{binding['binding_id']}/deliveries").json()
        assert any(
            d["kind"] == "agent_answer"
            and d["reference_id"] == final_msg["message_id"]
            and d["status"] == "blocked"
            for d in delivs_after
        )
        desk_delivs = ana.get(f"/api/channel-bindings/{desk_binding['binding_id']}/deliveries").json()
        assert any(
            d["kind"] == "agent_answer"
            and d["reference_id"] == final_msg["message_id"]
            and d["status"] == "recorded"
            and d["card_payload"]["type"] == "AdaptiveCard"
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
