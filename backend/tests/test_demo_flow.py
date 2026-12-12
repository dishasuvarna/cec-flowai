"""Edge cases of the hackathon approval flow as the college demo uses it (manual approvals, named approvers)."""
from datetime import date

from test_flow import SessionLocal, add_hackathon, client, hdr, make_team, seed  # noqa: F401

from app.models import Approval, Team, User

SUB5A = ["verdine.noronha", "aruna.kumari", "rajgopal.kt", "sunil.kumar", "rakshith.md", "saritha.suvarna"]
EM = lambda x: x + "@canaraengineering.in"  # noqa: E731
HOD = "hod@canaraengineering.in"


def pending(c, login):
    return c.get("/approvals/pending", headers=hdr(c, login)).json()


def decide(c, login, approval_id, decision="approve", comment=""):
    return c.post(f"/approvals/{approval_id}/decide", json={"decision": decision, "comment": comment},
                  headers=hdr(c, login))


def team(c, tid):
    return c.get(f"/teams/{tid}", headers=hdr(c, HOD)).json()


def test_stages_run_in_order_and_nothing_is_approved_early(client):
    tid, h = make_team(client, "4CB24CS001", [])
    t = client.post(f"/teams/{tid}/submit", headers=h).json()
    assert t["status"] == "in_review" and t["stage"] == "subject"
    assert all(a["status"] == "pending" for a in t["approvals"])
    names = {a["assignee_name"] for a in t["approvals"]}
    assert len(names) == 6 and all(a["subject_details"] for a in t["approvals"])
    # TG, CA and HOD see nothing until every subject teacher has approved
    for who in ("gurudeva.hiremath", "verdine.noronha"):
        assert all(p["stage"] == "subject" for p in pending(client, EM(who)))
    assert pending(client, HOD) == []

    # five of six subject teachers approve: still on the subject stage
    for who in SUB5A[:-1]:
        for p in pending(client, EM(who)):
            assert decide(client, EM(who), p["approval_id"]).status_code == 200
    t = team(client, tid)
    assert t["stage"] == "subject" and t["status"] == "in_review"
    assert [p for p in pending(client, EM("rakshith.md")) if p["stage"] == "tg"] == []
    # the last one approves: now the TG gets it
    last = pending(client, EM(SUB5A[-1]))[0]
    decide(client, EM(SUB5A[-1]), last["approval_id"])
    assert team(client, tid)["stage"] == "tg"


def test_wrong_person_and_double_decision_are_refused(client):
    tid, h = make_team(client, "4CB24CS001", [])
    client.post(f"/teams/{tid}/submit", headers=h)
    p = pending(client, EM("aruna.kumari"))[0]
    assert decide(client, EM("sunil.kumar"), p["approval_id"]).status_code == 403
    assert decide(client, "4CB24CS001", p["approval_id"]).status_code == 403
    assert decide(client, EM("aruna.kumari"), p["approval_id"]).status_code == 200
    assert decide(client, EM("aruna.kumari"), p["approval_id"]).status_code == 409
    # students can never approve
    assert client.get("/approvals/pending", headers=h).json() == []


def test_rejection_needs_a_reason_and_stops_everything(client):
    tid, h = make_team(client, "4CB24CS001", [])
    client.post(f"/teams/{tid}/submit", headers=h)
    p = pending(client, EM("aruna.kumari"))[0]
    assert decide(client, EM("aruna.kumari"), p["approval_id"], "reject", "  ").status_code == 400
    assert decide(client, EM("aruna.kumari"), p["approval_id"], "reject", "Internal test on that day").status_code == 200
    t = team(client, tid)
    assert t["status"] == "rejected"
    rej = [a for a in t["approvals"] if a["status"] == "rejected"]
    assert rej[0]["assignee_name"].startswith("Ms. Aruna") and "Internal test" in rej[0]["comment"]
    # the other teachers no longer have it waiting
    for who in SUB5A[1:]:
        assert pending(client, EM(who)) == []
    # and cannot approve it any more
    other = [a for a in t["approvals"] if a["status"] == "cancelled" and a["assignee_name"].startswith("Dr. Sunil")][0]
    assert decide(client, EM("sunil.kumar"), other["id"]).status_code == 409


def test_teacher_with_two_subjects_gets_one_request(client):
    # 5C: Ms. Sushma teaches SE&PM and Mini Project; student 4CB24CS129 is in 5C
    tid, h = make_team(client, "4CB24CS129", [])
    t = client.post(f"/teams/{tid}/submit", headers=h).json()
    sushma = [a for a in t["approvals"] if a["assignee_name"] == "Ms. Sushma"]
    assert len(sushma) == 1 and len(sushma[0]["subject_details"]) == 2


def test_no_classes_on_hackathon_days_skips_subject_stage(client):
    sunday = "2026-12-20"
    hid = add_hackathon(client, start=sunday, end=sunday)
    tid, h = make_team(client, "4CB24CS001", [], hackathon_id=hid)
    t = client.post(f"/teams/{tid}/submit", headers=h).json()
    assert t["stage"] == "tg" and not [a for a in t["approvals"] if a["stage"] == "subject"]


def test_unrelated_people_cannot_open_the_request(client):
    tid, h = make_team(client, "4CB24CS001", [])
    client.post(f"/teams/{tid}/submit", headers=h)
    assert client.get(f"/teams/{tid}", headers=hdr(client, "4CB24CS130")).status_code == 403
    assert client.get(f"/teams/{tid}", headers=hdr(client, EM("alok.ranjan"))).status_code == 403
    assert client.get(f"/teams/{tid}", headers=h).status_code == 200
    assert client.get(f"/teams/{tid}", headers=hdr(client, EM("aruna.kumari"))).status_code == 200
    assert client.get(f"/teams/{tid}", headers=hdr(client, "coord@canaraengineering.in")).status_code == 200
    # the student's own TG (not an approver yet) may look at it
    with SessionLocal() as db:
        tg = db.get(User, db.query(User).filter_by(usn="4CB24CS001").first().tg_id).email
    assert client.get(f"/teams/{tid}", headers=hdr(client, tg)).status_code == 200


def test_submit_twice_and_non_leader_are_refused(client):
    tid, h = make_team(client, "4CB24CS001", ["4CB24CS003"])
    assert client.post(f"/teams/{tid}/submit", headers=hdr(client, "4CB24CS003")).status_code in (403, 404)
    assert client.post(f"/teams/{tid}/submit", headers=h).status_code == 200
    assert client.post(f"/teams/{tid}/submit", headers=h).status_code == 409


def test_leave_forwarding_returns_when_leave_ends(client):
    t1 = EM("aruna.kumari")
    sub_id = client.get("/me", headers=hdr(client, EM("rajgopal.kt"))).json()["id"]
    tid, h = make_team(client, "4CB24CS001", [])
    client.post(f"/teams/{tid}/submit", headers=h)
    assert len(pending(client, t1)) == 1
    client.post("/me/leave", json={"on_leave": True, "substitute_id": sub_id}, headers=hdr(client, t1))
    assert pending(client, t1) == [] and len(pending(client, EM("rajgopal.kt"))) == 2
    client.post("/me/leave", json={"on_leave": False, "substitute_id": None}, headers=hdr(client, t1))
    assert len(pending(client, t1)) == 1 and len(pending(client, EM("rajgopal.kt"))) == 1
    # the trail shows who it was forwarded from while she was away
    client.post("/me/leave", json={"on_leave": True, "substitute_id": None}, headers=hdr(client, t1))
    t = team(client, tid)
    mine = [a for a in t["approvals"] if a["assignee_name"].startswith("Dr. Rajgopal") or "HoD" in (a["assignee_name"] or "")]
    assert any(a["original_assignee_name"] for a in mine)


def test_date_change_after_partial_approval_restarts_from_subject(client):
    tid, h = make_team(client, "4CB24CS001", [])
    client.post(f"/teams/{tid}/submit", headers=h)
    p = pending(client, EM("aruna.kumari"))[0]
    decide(client, EM("aruna.kumari"), p["approval_id"])
    r = client.patch(f"/teams/{tid}/dates", json={"start_date": "2026-12-22", "end_date": "2026-12-23"}, headers=h)
    assert r.status_code == 200
    t = team(client, tid)
    assert t["stage"] == "subject" and t["status"] == "in_review"
    live = [a for a in t["approvals"] if a["status"] == "pending"]
    assert live and not [a for a in t["approvals"] if a["status"] == "approved"]
    assert client.patch(f"/teams/{tid}/dates", json={"start_date": "2026-12-23", "end_date": "2026-12-22"},
                        headers=h).status_code == 400


def test_full_chain_ends_approved_with_named_trail_and_letter(client):
    tid, h = make_team(client, "4CB24CS028", [])
    client.post(f"/teams/{tid}/submit", headers=h)
    order = []
    for _ in range(12):
        t = team(client, tid)
        if t["status"] != "in_review":
            break
        for a in t["approvals"]:
            if a["status"] == "pending":
                with SessionLocal() as db:
                    email = db.get(User, a["assignee_id"]).email
                assert decide(client, email, a["id"]).status_code == 200
                order.append(a["stage"])
    t = team(client, tid)
    assert t["status"] == "approved" and t["letter_ready"]
    assert order == ["subject"] * 6 + ["tg", "ca", "hod"]
    assert all(a["assignee_name"] and a["decided_at"] for a in t["approvals"])
    assert client.get(f"/teams/{tid}/letter", headers=h).status_code == 200


def test_purchase_request_needs_reason_to_reject_and_cannot_be_decided_twice(client):
    h = hdr(client, "4CB24CS001")
    r = client.post("/requests", json={"title": "Raspberry Pi kit", "description": "Need it for IoT project",
                                       "category": "purchase_approval", "amount": 9000}, headers=h).json()
    who = r["assigned_to_email"] if "assigned_to_email" in r else None
    with SessionLocal() as db:
        from app.models import InstitutionalRequest
        login = db.get(User, db.get(InstitutionalRequest, r["id"]).assigned_to_id).email
    assert client.post(f"/requests/{r['id']}/decide", json={"decision": "reject", "comment": ""},
                       headers=hdr(client, login)).status_code == 400
    assert client.post(f"/requests/{r['id']}/decide", json={"decision": "reject", "comment": "Over budget"},
                       headers=hdr(client, login)).status_code == 200
    assert client.post(f"/requests/{r['id']}/decide", json={"decision": "approve", "comment": ""},
                       headers=hdr(client, login)).status_code == 409
    mine = client.get("/requests", headers=h).json()
    assert mine[0]["status"] == "rejected" and mine[0]["decision_comment"] == "Over budget"
