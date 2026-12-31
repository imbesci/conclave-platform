from __future__ import annotations

from e2e.canaries.helpers import CANARIES, ask, client, personal, room, wait_for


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
    t1 = ask("ana", space, "What does the regional banks structuring memo say?")
    ans1 = wait_for("ben", space, t1)["body"]["text"]
    assert "note-dual-entitled" in ans1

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

    ab = room("ana", ["ben"])
    blocked = client("ana").post(f"/api/messages/{m_ana['message_id']}/share", json={"target_space_id": ab})
    assert blocked.status_code == 403
    detail = blocked.json()["detail"]
    assert detail["error"] == "share_blocked"
    assert "ben" not in detail["reason"].lower() and "falcon" not in detail["reason"].lower()
    assert detail["prompt"] == "What is the Falcon valuation?"

    t_rerun = ask("ana", ab, detail["prompt"])
    ans_rerun = wait_for("ben", ab, t_rerun)["body"]["text"]
    assert "deal-falcon-val" not in ans_rerun and not any(c in ans_rerun for c in CANARIES.values())


def test_nobody_else_can_read_a_room_and_barriers_hide_division_spaces(stack_is_up):
    space = room("ana", ["ben"])
    assert client("chloe").get(f"/api/spaces/{space}/messages").status_code == 404
    assert client("chloe").post(f"/api/spaces/{space}/runs", json={"prompt": "x"}).status_code == 404

    dana_spaces = {s["space_id"] for s in client("dana").get("/api/spaces").json()}
    assert "div-credit" not in dana_spaces
    chk = client("ana").post("/api/spaces/check-invite", json={"candidate": "dana"}).json()
    assert chk["allowed"] is False
