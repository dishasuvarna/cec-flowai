import io
import os
import tempfile
from datetime import date

_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["DATA_DIR"] = _tmp

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from reportlab.pdfgen import canvas  # noqa: E402

import seed  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Hackathon, Team, TeamMember  # noqa: E402

# Staff involved in 5A approvals (subjects, TG, CA, HOD)
STAFF = [
    "aruna.kumari@canaraengineering.in",
    "rajgopal.kt@canaraengineering.in",
    "sunil.kumar@canaraengineering.in",
    "verdine.noronha@canaraengineering.in",
    "saritha.suvarna@canaraengineering.in",
    "rakshith.md@canaraengineering.in",
    "hod@canaraengineering.in",
]


@pytest.fixture()
def client():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        seed.run(db)
    with TestClient(app) as c:
        yield c


def hdr(c, login):
    r = c.post("/auth/login", json={"login": login, "password": "password123"})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}


def add_hackathon(c, name="HackX 2026", start="2026-12-18", end="2026-12-19"):
    r = c.post("/admin/hackathons", json={
        "name": name, "organizer": "Canara Engineering College",
        "start_date": start, "end_date": end, "semester": seed.SEM,
    }, headers=hdr(c, "coord@canaraengineering.in"))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def make_team(c, leader, members, hackathon_id=None, name="Alpha"):
    hid = hackathon_id or add_hackathon(c)
    h = hdr(c, leader)
    t = c.post("/teams", json={"name": name, "hackathon_id": hid}, headers=h).json()
    for usn in members:
        assert c.post(f"/teams/{t['id']}/invite", json={"usn": usn}, headers=h).status_code == 200
        assert c.post(f"/teams/{t['id']}/respond", json={"accept": True}, headers=hdr(c, usn)).status_code == 200
    return t["id"], h


def approve_all(c, team_id, only=None):
    """Staff keep approving whatever is pending until the team is no longer in_review."""
    for _ in range(12):
        status = c.get(f"/teams/{team_id}", headers=hdr(c, STAFF[-1])).json()["status"]
        if status != "in_review":
            return status
        for s in (only or STAFF):
            h = hdr(c, s)
            for p in c.get("/approvals/pending", headers=h).json():
                if p["team"]["id"] == team_id:
                    r = c.post(f"/approvals/{p['approval_id']}/decide",
                               json={"decision": "approve", "comment": "ok"}, headers=h)
                    assert r.status_code == 200, r.text
    return c.get(f"/teams/{team_id}", headers=hdr(c, STAFF[-1])).json()["status"]


def add_past_hackathons(usns):
    with SessionLocal() as db:
        for n in (1, 2):
            h = Hackathon(name=f"Past Event {n}", semester=seed.SEM,
                          start_date=date(2026, 9, n * 7), end_date=date(2026, 9, n * 7 + 1))
            db.add(h)
            db.flush()
            t = Team(name=f"Past Team {n}", leader_usn=usns[0], hackathon_id=h.id,
                     start_date=h.start_date, end_date=h.end_date, status="completed", route="fast")
            db.add(t)
            db.flush()
            for usn in usns:
                db.add(TeamMember(team_id=t.id, usn=usn, status="accepted"))
        db.commit()


def test_student_pdf_brochure_autofill(client):
    buf = io.BytesIO()
    cv = canvas.Canvas(buf)
    cv.drawString(72, 750, "Name of the Event: HackMangalore 2026")
    cv.drawString(72, 730, "Organizing Institution: NITK Surathkal")
    cv.drawString(72, 710, "Dates: 21/12/2026 to 22/12/2026")
    cv.save()
    r = client.post("/hackathons/from-pdf",
                    files={"file": ("brochure.pdf", buf.getvalue(), "application/pdf")},
                    headers=hdr(client, "4CB24CS001"))
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["name"] == "HackMangalore 2026"
    assert data["organizer"] == "NITK Surathkal"
    assert data["start_date"] == "2026-12-21" and data["end_date"] == "2026-12-22"
    assert data["brochure_ready"] is True
    assert client.get(f"/hackathons/{data['id']}/brochure", headers=hdr(client, "4CB24CS001")).status_code == 200


def test_fast_route_full_flow(client):
    tid, h = make_team(client, "4CB24CS001", ["4CB24CS003", "4CB24CS008"])
    team = client.post(f"/teams/{tid}/submit", headers=h).json()
    assert team["route"] == "fast" and team["stage"] == "subject"
    assert len([a for a in team["approvals"] if a["stage"] == "subject"]) == 6
    assert all(m["email"] and m["phone"] and m["min_attendance"] is not None for m in team["members"])

    assert approve_all(client, tid) == "approved"
    assert client.get(f"/teams/{tid}/letter", headers=h).status_code == 200

    coord = hdr(client, "coord@canaraengineering.in")
    assert tid in [t["id"] for t in client.get("/coordinator/teams", headers=coord).json()]

    assert client.post(f"/coordinator/teams/{tid}/complete", headers=coord).status_code == 409
    for usn in ("4CB24CS001", "4CB24CS003", "4CB24CS008"):
        r = client.post(f"/teams/{tid}/certificates", files={"file": ("c.pdf", b"x")}, headers=hdr(client, usn))
        assert r.status_code == 200
    assert client.post(f"/coordinator/teams/{tid}/complete", headers=coord).json()["status"] == "completed"


def test_low_attendance_goes_slow_route_tg_first(client):
    tid, h = make_team(client, "4CB24CS001", ["4CB24CS002"])
    team = client.post(f"/teams/{tid}/submit", headers=h).json()
    assert team["route"] == "slow" and team["stage"] == "tg"
    flagged = [m for m in team["members"] if m["usn"] == "4CB24CS002"][0]
    assert flagged["flag"] == "needs_meeting" and "BCS503-5A" in flagged["reason"]
    assert approve_all(client, tid) == "approved"


def test_two_hackathon_limit_and_blocked(client):
    add_past_hackathons(["4CB24CS008", "4CB24CS002"])
    tid, h = make_team(client, "4CB24CS001", ["4CB24CS008", "4CB24CS002"])
    team = client.post(f"/teams/{tid}/submit", headers=h).json()
    st = {m["usn"]: m for m in team["members"]}
    assert st["4CB24CS008"]["flag"] == "needs_meeting"
    assert st["4CB24CS002"]["status"] == "rejected"
    assert team["route"] == "slow"
    assert approve_all(client, tid) == "approved"


def test_hod_can_override_rejected_member(client):
    add_past_hackathons(["4CB24CS002"])
    tid, h = make_team(client, "4CB24CS001", ["4CB24CS002"])
    client.post(f"/teams/{tid}/submit", headers=h)
    r = client.post(f"/teams/{tid}/hod-override", json={"usn": "4CB24CS002"},
                    headers=hdr(client, "hod@canaraengineering.in"))
    assert r.status_code == 200
    assert [m for m in r.json()["members"] if m["usn"] == "4CB24CS002"][0]["status"] == "accepted"


def test_same_dates_overlap_blocked_different_dates_ok(client):
    h1 = add_hackathon(client, "Hack 1", "2026-12-18", "2026-12-19")
    make_team(client, "4CB24CS001", ["4CB24CS003"], hackathon_id=h1, name="A")

    h2 = add_hackathon(client, "OverlapHack", "2026-12-18", "2026-12-20")
    h = hdr(client, "4CB24CS008")
    t2 = client.post("/teams", json={"name": "B", "hackathon_id": h2}, headers=h).json()
    r = client.post(f"/teams/{t2['id']}/invite", json={"usn": "4CB24CS003"}, headers=h)
    assert r.status_code == 409

    h3 = add_hackathon(client, "LaterHack", "2027-01-08", "2027-01-09")
    t3 = client.post("/teams", json={"name": "C", "hackathon_id": h3}, headers=h).json()
    r = client.post(f"/teams/{t3['id']}/invite", json={"usn": "4CB24CS003"}, headers=h)
    assert r.status_code == 200


def test_subject_teacher_rejection_rejects_team(client):
    tid, h = make_team(client, "4CB24CS001", [])
    client.post(f"/teams/{tid}/submit", headers=h)
    t1 = hdr(client, "aruna.kumari@canaraengineering.in")
    p = client.get("/approvals/pending", headers=t1).json()[0]
    client.post(f"/approvals/{p['approval_id']}/decide", json={"decision": "reject", "comment": "exam"}, headers=t1)
    assert client.get(f"/teams/{tid}", headers=h).json()["status"] == "rejected"


def test_tg_rejects_one_member_others_continue(client):
    add_past_hackathons(["4CB24CS008"])
    tid, h = make_team(client, "4CB24CS008", ["4CB24CS002"])
    client.post(f"/teams/{tid}/submit", headers=h)
    tg = hdr(client, "rakshith.md@canaraengineering.in")
    p = client.get("/approvals/pending", headers=tg).json()[0]
    r = client.post(f"/approvals/{p['approval_id']}/decide",
                    json={"decision": "reject", "reject_usns": ["4CB24CS002"], "comment": "no"}, headers=tg)
    team = r.json()
    st = {m["usn"]: m["status"] for m in team["members"]}
    assert st["4CB24CS002"] == "rejected" and st["4CB24CS008"] == "accepted"
    assert team["stage"] == "ca"


def test_hod_meet_in_person_then_approve(client):
    tid, h = make_team(client, "4CB24CS001", [])
    client.post(f"/teams/{tid}/submit", headers=h)
    approve_all(client, tid, only=STAFF[:-1])
    hod = hdr(client, "hod@canaraengineering.in")
    p = client.get("/approvals/pending", headers=hod).json()[0]
    r = client.post(f"/approvals/{p['approval_id']}/decide", json={"decision": "meet_in_person"}, headers=hod)
    assert r.json()["status"] == "in_review"
    p = client.get("/approvals/pending", headers=hod).json()[0]
    assert p["status"] == "meet_in_person"
    r = client.post(f"/approvals/{p['approval_id']}/decide", json={"decision": "approve"}, headers=hod)
    assert r.json()["status"] == "approved"


def test_date_change_restarts_and_alerts(client):
    tue_wed_id = add_hackathon(client, "Midweek Hack", "2026-12-22", "2026-12-23")
    tid, h = make_team(client, "4CB24CS001", ["4CB24CS031"], hackathon_id=tue_wed_id)
    team = client.post(f"/teams/{tid}/submit", headers=h).json()
    assert team["route"] == "slow"
    r = client.patch(f"/teams/{tid}/dates", json={"start_date": "2026-12-25", "end_date": "2026-12-26"}, headers=h)
    assert r.status_code == 200
    team = r.json()
    assert team["route"] == "fast"
    subj = [a for a in team["approvals"] if a["stage"] == "subject" and a["status"] == "pending"]
    assert len(subj) == 6
    msgs = [n["message"] for n in client.get("/notifications", headers=hdr(client, "gurudeva.hiremath@canaraengineering.in")).json()]
    assert any("Dates of team" in m for m in msgs)


def test_teacher_on_leave_forwards_to_substitute(client):
    t1 = hdr(client, "aruna.kumari@canaraengineering.in")
    t2_id = client.get("/me", headers=hdr(client, "rajgopal.kt@canaraengineering.in")).json()["id"]
    client.post("/me/leave", json={"on_leave": True, "substitute_id": t2_id}, headers=t1)
    tid, h = make_team(client, "4CB24CS001", [])
    client.post(f"/teams/{tid}/submit", headers=h)
    assert client.get("/approvals/pending", headers=t1).json() == []
    items = client.get("/approvals/pending", headers=hdr(client, "rajgopal.kt@canaraengineering.in")).json()
    assert len(items) == 2 and any(i["forwarded"] for i in items)


def test_excel_upload(client):
    path = seed.write_excel()
    with open(path, "rb") as f:
        r = client.post("/admin/attendance/upload", files={"file": ("real_attendance.xlsx", f.read())},
                        headers=hdr(client, "hod@canaraengineering.in"))
    assert r.status_code == 200 and r.json()["errors"] == [] and r.json()["rows_saved"] == 2802


def test_aadhaar_vtu_login_and_mentees_and_hst01(client):
    # Student login via USN + primary Aadhaar (with spaces) and alt Aadhaar
    r1 = client.post("/auth/login", json={"login": "4CB24CS001", "aadhaar": "0835 7269 9943"})
    assert r1.status_code == 200 and r1.json()["role"] == "student"
    r2 = client.post("/auth/login", json={"login": "4CB24CS001", "aadhaar": "015881399869"})
    assert r2.status_code == 200
    stu_hdr = {"Authorization": f"Bearer {r2.json()['token']}"}

    # Faculty login via VTU ID + Aadhaar (Ms. Verdine Saviola Noronha, CA of 5A + TG of 6 students)
    rf = client.post("/auth/login", json={"login": "4CBCS0002672", "aadhaar": "166093908262"})
    assert rf.status_code == 200 and rf.json()["role"] == "ca"
    fac_hdr = {"Authorization": f"Bearer {rf.json()['token']}"}

    mentees = client.get("/me/mentees", headers=fac_hdr).json()
    assert len(mentees["ca_students"]) == 65
    assert len(mentees["tg_students"]) == 6

    # HST-01: Student submits a grievance -> classified as student_grievance, routed to TG (Dr. Rakshith M D)
    req = client.post("/requests", json={
        "title": "Lab WiFi connectivity issue",
        "description": "Facing frequent WiFi drops in CSE Lab 2 during project hours.",
    }, headers=stu_hdr)
    assert req.status_code == 200
    body = req.json()
    assert body["category"] == "student_grievance"
    assert "POL-GRIEV-01" in body["policy_matched"]
    assert body["assigned_to_name"] == "Dr. Rakshith M D"

    # Assigned TG approves via human checkpoint
    tg_login = client.post("/auth/login", json={"login": "4SUCS0004744", "aadhaar": "139444124732"})
    tg_hdr = {"Authorization": f"Bearer {tg_login.json()['token']}"}
    dec = client.post(f"/requests/{body['id']}/decide", json={"decision": "approve", "comment": "Escalated to IT"}, headers=tg_hdr)
    assert dec.status_code == 200 and dec.json()["status"] == "approved"

    logs = client.get("/audit-logs", headers=tg_hdr).json()
    assert len(logs) >= 2


# ---------------------------------------------------------------- multi-agent + profile
def _stu(client):
    return hdr(client, "4CB24CS001")


def test_agent_pipeline_classifies_routes_and_traces(client):
    h = _stu(client)
    r = client.post("/requests", json={"title": "Buy Raspberry Pi kits",
                                        "description": "Need 4 Raspberry Pi boards for the IoT project, quotation attached.",
                                        "amount": 25000}, headers=h).json()
    assert r["category"] == "purchase_approval"
    assert r["assigned_to_role"] == "hod"            # > Rs.10,000 goes to HOD
    agents_used = [s["agent"] for s in r["agent_trace"]]
    assert agents_used == ["Intake Agent", "Classification Agent", "Policy Agent",
                           "Eligibility Agent", "Routing Agent", "Notification Agent"]
    trace = client.get(f"/requests/{r['id']}/trace", headers=h).json()
    assert len(trace) == 6


def test_manual_category_wins_and_small_purchase_goes_to_coordinator(client):
    h = _stu(client)
    r = client.post("/requests", json={"title": "Sensor refund", "category": "purchase_approval",
                                        "description": "Reimbursement for sensors bought for the lab demo.",
                                        "amount": 800}, headers=h).json()
    assert r["assigned_to_role"] == "coordinator"
    assert r["agent_trace"][1]["confidence"] == 1.0


def test_escalation_agent_moves_overdue_grievance_to_hod(client):
    from datetime import datetime, timedelta
    from app.agents import run_escalation_sweep
    from app.models import InstitutionalRequest
    h = _stu(client)
    r = client.post("/requests", json={"title": "Lab PC broken",
                                        "description": "Lab PC 14 is not working since last week, complaint raised."},
                    headers=h).json()
    assert r["assigned_to_role"] != "hod"
    with SessionLocal() as db:
        run_escalation_sweep(db, now=datetime.utcnow() + timedelta(hours=60))
        db.commit()
        assert db.get(InstitutionalRequest, r["id"]).assigned_to_id != r["assigned_to_id"]
    hod = hdr(client, "hod@canaraengineering.in")
    sweep = client.post("/agents/sweep", headers=hod)
    assert sweep.status_code == 200
    assert client.post("/agents/sweep", headers=h).status_code == 403


def test_profile_for_every_role(client):
    s = client.get("/me/profile", headers=_stu(client)).json()
    assert s["role"] == "student" and s["student"]["teacher_guardian"]
    assert s["student"]["attendance"]["subjects"] and s["student"]["hackathon_limit"] == 2
    t = client.get("/me/profile", headers=hdr(client, "verdine.noronha@canaraengineering.in")).json()
    assert t["staff"]["ca_students"] == 65
    h = client.get("/me/profile", headers=hdr(client, "hod@canaraengineering.in")).json()
    assert h["role"] == "hod" and "staff" in h
    bad = client.patch("/me/profile", json={"phone": "abc"}, headers=_stu(client))
    assert bad.status_code == 400
    ok = client.patch("/me/profile", json={"phone": "98765 43210"}, headers=_stu(client))
    assert ok.status_code == 200 and ok.json()["phone"] == "9876543210"


def test_student_audit_logs_are_scoped(client):
    h = _stu(client)
    client.post("/requests", json={"title": "WiFi issue", "description": "WiFi not working in the hostel block."}, headers=h)
    other = hdr(client, "4CB23CS001")
    assert client.get("/audit-logs", headers=other).json() == []
    assert len(client.get("/audit-logs", headers=h).json()) >= 5
