from __future__ import annotations

import json

import httpx

from e2e.canaries.helpers import EDGE, ask, client, room, wait_for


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

    assert chloe.get(f"/api/spaces/{sp}/artifacts/{chart_v1_id}").status_code == 404
    assert chloe.get(f"/api/artifacts/{chart_v1_id}/content").status_code == 404

    cmt = ben.post(
        f"/api/spaces/{sp}/artifacts/{chart_v1_id}/comments",
        json={"body": "Increase closing leverage stress to 4.8x", "anchor": {"label": "Closing bar"}},
    )
    assert cmt.status_code == 201, cmt.text
    cmt_id = cmt.json()["comment_id"]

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

    t_html = ask("ana", sp, "Create an HTML brief dashboard for Northwind credit")
    m_html = wait_for("ben", sp, t_html)
    html_arts = m_html["body"].get("artifacts") or []
    assert html_arts, f"expected HTML artifact on message: {m_html}"
    html_raw = ben.get(f"/api/artifacts/{html_arts[0]}/content")
    assert html_raw.status_code == 200
    assert html_raw.headers.get("content-security-policy") == "default-src 'none'; sandbox"
    assert html_raw.headers.get("x-content-type-options") == "nosniff"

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

    t_div = ask("ana", "div-credit", "Generate a grouped bar chart comparing Northwind facilities")
    m_div = wait_for("ana", "div-credit", t_div)
    assert m_div["body"].get("artifacts"), f"expected artifacts.* permitted in div-credit: {m_div}"
