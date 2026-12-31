from __future__ import annotations

import time

from e2e.canaries.helpers import CANARIES, EDGE, _e2e_pdf, _ws_collect_frames, ask, client, room, wait_for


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
        (
            s
            for s in msg["body"].get("sources", [])
            if s["server"] == "docs" and s["object_ref"].startswith("pdf-northwind-ic-memo#")
        ),
        None,
    )
    assert pdf_src is not None, (
        f"expected pdf-northwind-ic-memo citation chip in sources={msg['body'].get('sources')}"
    )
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
    assert client("chloe").get("/api/citations", params=cite_params).status_code == 404


def test_in_room_file_upload_citations_and_live_streaming_e2e(stack_is_up):
    """End-to-end: upload a multi-page PDF into a room, attach it to a run, receive real-time WebSocket
    activity & token stream frames, verify Click-to-Verify page citations, and enforce epoch isolation."""
    import threading
    from urllib.parse import urlparse

    space = room("ana", ["ben"])
    pdf_bytes = _e2e_pdf(
        [
            "Page 1 Zephyr Holdings Acquisition Term Sheet 4.2x Leverage",
            "Page 2 Zephyr Revolving Facility 85M Undrawn Liquidity",
        ]
    )
    up = client("ana").post(
        f"/api/spaces/{space}/files",
        files={"file": ("zephyr-term-sheet.pdf", pdf_bytes, "application/pdf")},
        data={"post_message": "true", "caption": "Sharing Zephyr term sheet"},
    )
    assert up.status_code == 201, up.text
    art_id = up.json()["artifact_id"]
    assert up.json()["page_count"] == 2

    parsed = urlparse(EDGE)
    ws_frames: list[dict] = []
    stop_ws = threading.Event()
    ws_thread = threading.Thread(
        target=_ws_collect_frames,
        args=(
            parsed.hostname or "localhost",
            parsed.port or 8080,
            f"/api/spaces/{space}/live?as=ben",
            stop_ws,
            ws_frames,
        ),
        daemon=True,
    )
    ws_thread.start()
    time.sleep(0.35)

    try:
        r = client("ana").post(
            f"/api/spaces/{space}/runs",
            json={
                "prompt": "Summarize the attached Zephyr term sheet leverage and liquidity",
                "artifact_ids": [art_id],
            },
        )
        assert r.status_code == 201, r.text
        tid = r.json()["task_id"]
        msg = wait_for("ben", space, tid)
    finally:
        time.sleep(0.25)
        stop_ws.set()
        ws_thread.join(timeout=3)

    rf_src = next(
        (
            s
            for s in msg["body"].get("sources", [])
            if s["server"] == "room_files" and s["object_ref"].startswith(f"{art_id}#")
        ),
        None,
    )
    assert rf_src is not None, f"expected room_files citation in sources={msg['body'].get('sources')}"
    cite_params = {
        "server": "room_files",
        "object_ref": rf_src["object_ref"],
        "message_id": msg["message_id"],
    }
    cit = client("ben").get("/api/citations", params=cite_params)
    assert cit.status_code == 200, cit.text
    assert cit.json()["evidence"]["page"] in (1, 2)
    assert any(a["artifact_id"] == art_id for a in cit.json()["related_artifacts"])
    assert client("chloe").get("/api/citations", params=cite_params).status_code == 404

    stream_events = [
        f["stream"]
        for f in ws_frames
        if isinstance(f.get("stream"), dict) and f["stream"].get("task_id") == tid
    ]
    assert any(e.get("kind") == "activity" for e in stream_events), (
        f"expected live activity stream frame, got {stream_events}"
    )
    assert any(e.get("kind") == "token" and e.get("text") for e in stream_events), (
        f"expected live token stream frame, got {stream_events}"
    )

    client("ana").post(f"/api/spaces/{space}/members", json={"principal_id": "chloe"}).raise_for_status()
    assert client("chloe").get(f"/api/spaces/{space}/files/{art_id}/preview").status_code == 404
    assert client("chloe").get(f"/api/artifacts/{art_id}").status_code == 404
    t2 = ask("chloe", space, "What does the uploaded Zephyr file say?")
    m2 = wait_for("chloe", space, t2)
    assert "Zephyr Holdings" not in m2["body"]["text"] and "85M Undrawn" not in m2["body"]["text"]
