import asyncio
import io
import re
import shutil
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path
from typing import List, Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from openpyxl import load_workbook
from pydantic import BaseModel
from sqlalchemy.orm import Session

from . import agents, attendance_sync, autopilot, automation_api, certs, chaser, leaves as leaves_mod, policy_store, scheduler
from . import workflow as wf
from .config import ATTENDANCE_MIN, BROCHURE_DIR, CERT_DIR, MAX_HACKATHONS_PER_SEM
from .db import Base, SessionLocal, engine, get_db
from .models import (Approval, Attendance, AuditLog, Certificate, Hackathon, InstitutionalRequest,
                     Notification, PolicyClause, Subject, Team, TeamMember, User)
from .models import AgentInsight
from .pdf_extract import _semester_for, extract_hackathon_from_file, kind_of, media_type_of
from .rules import count_hackathons, find_overlap
from .security import current_user, make_token, require, verify_password


@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine)
    tasks = scheduler.start()
    yield
    for t in tasks:
        t.cancel()


app = FastAPI(title="Hackathon Permission Portal", lifespan=lifespan)
app.include_router(leaves_mod.router)
app.include_router(automation_api.router)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


# ------------------------------------------------------------------ schemas
class LoginIn(BaseModel):
    login: str          # USN, VTU ID, or email
    aadhaar: Optional[str] = None
    password: Optional[str] = None


class RequestIn(BaseModel):
    title: str
    description: str
    category: Optional[str] = None      # optional hint: event_permission | student_grievance | purchase_approval
    amount: Optional[float] = None


class RequestDecisionIn(BaseModel):
    decision: str                       # approve | reject | meet_in_person
    comment: str = ""


class HackathonIn(BaseModel):
    name: str
    organizer: Optional[str] = None
    start_date: date
    end_date: date
    semester: str


class TeamIn(BaseModel):
    name: str
    hackathon_id: int


class InviteIn(BaseModel):
    usn: str


class RespondIn(BaseModel):
    accept: bool


class DatesIn(BaseModel):
    start_date: date
    end_date: date


class DecisionIn(BaseModel):
    decision: str                       # approve | reject | meet_in_person
    comment: str = ""
    reject_usns: List[str] = []         # for TG/CA: reject only these members


class OverrideIn(BaseModel):
    usn: str


class LeaveIn(BaseModel):
    on_leave: bool
    substitute_id: Optional[int] = None


# ------------------------------------------------------------------ helpers
def get_team(db: Session, team_id: int) -> Team:
    t = db.get(Team, team_id)
    if not t:
        raise HTTPException(404, "Team not found")
    return t


def _approval_view(db: Session, a: Approval) -> dict:
    """One row of the approval trail: who is (or was) responsible, for which subjects, and the outcome."""
    who = db.get(User, a.assignee_id)
    orig = db.get(User, a.original_assignee_id) if a.original_assignee_id else None
    details = []
    for code in [c.strip() for c in (a.subjects or "").split(",") if c.strip()]:
        sub = db.query(Subject).filter(Subject.code == code).first()
        details.append({"code": code, "name": sub.name if sub else ""})
    return {"id": a.id, "stage": a.stage, "assignee_id": a.assignee_id,
            "assignee_name": who.name if who else None,
            "original_assignee_name": orig.name if orig and orig.id != a.assignee_id else None,
            "status": a.status, "subjects": a.subjects, "subject_details": details,
            "usns": a.usns, "comment": a.comment,
            "decided_at": a.decided_at.isoformat() + "Z" if a.decided_at else None,
            "auto": (a.comment or "").startswith("[Autopilot]")}


def team_view(db: Session, t: Team) -> dict:
    h = db.get(Hackathon, t.hackathon_id)
    members = []
    for m in db.query(TeamMember).filter(TeamMember.team_id == t.id).all():
        u = db.query(User).filter(User.usn == m.usn).first()
        att_rows = db.query(Attendance).filter(Attendance.usn == m.usn).all()
        att_list = _subject_list(db, att_rows)
        members.append({"usn": m.usn, "status": m.status, "flag": m.flag, "reason": m.reason,
                        "hod_override": m.hod_override,
                        "name": u.name if u else None, "email": u.email if u else None,
                        "phone": u.phone if u else None,
                        "attendance": att_list})
    approvals = [_approval_view(db, a) for a in db.query(Approval).filter(Approval.team_id == t.id).order_by(Approval.id)]
    return {"id": t.id, "name": t.name, "status": t.status, "route": t.route,
            "stage": wf.current_stage(t) if t.status == "in_review" and t.route else None,
            "leader_usn": t.leader_usn, "hackathon": h.name, "hackathon_id": h.id,
            "organizer": h.organizer, "brochure_ready": bool(h.brochure_path),
            "start_date": t.start_date, "end_date": t.end_date,
            "letter_ready": bool(t.letter_path), "members": members, "approvals": approvals}


def need_leader(db, team_id, user) -> Team:
    t = get_team(db, team_id)
    if user.usn != t.leader_usn:
        raise HTTPException(403, "Only the team leader can do this")
    return t


def log_audit(db: Session, actor: Optional[User], agent_name: str, action: str,
              entity_type: str, entity_id: Optional[int], details: str = ""):
    db.add(AuditLog(
        actor_id=actor.id if actor else None,
        actor_name=actor.name if actor else "System",
        agent_name=agent_name,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details=details,
    ))


# ------------------------------------------------------------------ auth
@app.post("/auth/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    key = body.login.strip()
    u = db.query(User).filter(
        (User.usn == key.upper()) | (User.vtu_id == key.upper()) | (User.email == key.lower())
    ).first()
    if not u:
        raise HTTPException(401, "Invalid USN / VTU ID or Aadhaar")
    if body.aadhaar is not None:
        norm = body.aadhaar.replace(" ", "").strip()
        if not norm or norm not in {u.aadhaar, u.alt_aadhaar}:
            raise HTTPException(401, "Invalid USN / VTU ID or Aadhaar")
    elif body.password is not None:
        if not verify_password(body.password, u.password_hash):
            raise HTTPException(401, "Wrong login or password")
    else:
        raise HTTPException(401, "Aadhaar number is required")
    return {"token": make_token(u.id), "role": u.role, "name": u.name}


@app.get("/me")
def me(u: User = Depends(current_user), db: Session = Depends(get_db)):
    return {"id": u.id, "usn": u.usn, "vtu_id": u.vtu_id, "name": u.name, "email": u.email,
            "phone": u.phone, "role": u.role, "on_leave": u.on_leave,
            "autopilot": autopilot.mode(db)}


class ProfileIn(BaseModel):
    phone: Optional[str] = None


def _subject_list(db: Session, rows) -> list:
    """Raw per-subject attendance with the subject's faculty. No minimum or average is calculated."""
    out = []
    for r in rows:
        sub = db.get(Subject, r.subject_id)
        t = db.get(User, sub.teacher_id) if sub and sub.teacher_id else None
        out.append({"code": sub.code if sub else "?", "name": sub.name if sub else "",
                    "faculty": t.name if t else None, "percent": r.percent})
    out.sort(key=lambda x: x["code"])
    return out


def _att_summary(db: Session, usn: str) -> dict:
    rows = db.query(Attendance).filter(Attendance.usn == usn).all()
    return {"subjects": _subject_list(db, rows)}


@app.get("/me/profile")
def my_profile(u: User = Depends(current_user), db: Session = Depends(get_db)):
    """One profile payload for every role: identity + role-specific stats."""
    def person(uid):
        x = db.get(User, uid) if uid else None
        return {"id": x.id, "name": x.name, "email": x.email, "phone": x.phone} if x else None

    base = {"id": u.id, "name": u.name, "email": u.email, "phone": u.phone, "role": u.role,
            "usn": u.usn, "vtu_id": u.vtu_id, "on_leave": u.on_leave,
            "substitute": person(u.substitute_id)}
    base["requests"] = {
        "total": db.query(InstitutionalRequest).filter(InstitutionalRequest.requester_id == u.id).count(),
        "pending": db.query(InstitutionalRequest).filter(InstitutionalRequest.requester_id == u.id,
                                                        InstitutionalRequest.status == "pending").count(),
    }
    if u.role == "student":
        sems = {h.semester for h in db.query(Hackathon).all()}
        cur = max(sems) if sems else None
        teams = (db.query(Team).join(TeamMember, TeamMember.team_id == Team.id)
                 .filter(TeamMember.usn == u.usn, TeamMember.status == "accepted").all())
        base["student"] = {
            "teacher_guardian": person(u.tg_id), "class_advisor": person(u.ca_id),
            "attendance": _att_summary(db, u.usn),
            "hackathons_this_sem": count_hackathons(db, u.usn, cur) if cur else 0,
            "hackathon_limit": MAX_HACKATHONS_PER_SEM,
            "teams": [{"id": t.id, "name": t.name, "status": t.status} for t in teams],
            "leaves": [leaves_mod.view(db, x) for x in
                       db.query(leaves_mod.Leave).filter(leaves_mod.Leave.usn == u.usn)
                       .order_by(leaves_mod.Leave.id.desc()).limit(5).all()],
        }
    else:
        taught = db.query(Subject).filter(Subject.teacher_id == u.id).all()
        base["staff"] = {
            "subjects": [{"code": s.code, "name": s.name} for s in taught],
            "tg_students": db.query(User).filter(User.role == "student", User.tg_id == u.id).count(),
            "ca_students": db.query(User).filter(User.role == "student", User.ca_id == u.id).count(),
            "pending_approvals": db.query(Approval).filter(Approval.assignee_id == u.id,
                                                          Approval.status.in_(["pending", "meet_in_person"])).count(),
            "pending_requests": db.query(InstitutionalRequest).filter(
                InstitutionalRequest.assigned_to_id == u.id,
                InstitutionalRequest.status.in_(["pending", "meet_in_person"])).count(),
            "decisions_made": db.query(AuditLog).filter(AuditLog.actor_id == u.id,
                                                       AuditLog.agent_name == "Human Checkpoint Agent").count(),
        }
    return base


@app.patch("/me/profile")
def update_profile(body: ProfileIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.phone is not None:
        phone = re.sub(r"[\s-]", "", body.phone)
        if phone and not re.fullmatch(r"\+?\d{10,13}", phone):
            raise HTTPException(400, "Enter a valid phone number (10 to 13 digits)")
        u.phone = phone
    db.commit()
    return my_profile(u, db)


@app.get("/me/mentees")
def my_mentees(u: User = Depends(require("teacher", "tg", "ca", "hod", "coordinator")),
               db: Session = Depends(get_db)):
    """Return this faculty member's assigned TG mentee list and CA class student list."""
    def serialize(students):
        out = []
        for s in students:
            att = _subject_list(db, db.query(Attendance).filter(Attendance.usn == s.usn).all())
            out.append({
                "id": s.id,
                "usn": s.usn,
                "name": s.name,
                "email": s.email,
                "phone": s.phone,
                "attendance": att,
            })
        return out

    tg_students = db.query(User).filter(User.role == "student", User.tg_id == u.id).order_by(User.usn).all()
    ca_students = db.query(User).filter(User.role == "student", User.ca_id == u.id).order_by(User.usn).all()
    return {
        "tg_students": serialize(tg_students),
        "ca_students": serialize(ca_students),
    }


@app.get("/me/subject-attendance")
def my_subject_attendance(on: Optional[date] = None,
                          u: User = Depends(require("teacher", "tg", "ca", "hod", "coordinator")),
                          db: Session = Depends(get_db)):
    """Faculty view: for every subject this person teaches, each student's attendance in that subject,
    plus the approved sick / function leave that covers the chosen date (default today)."""
    from .models import Leave
    day = on or date.today()
    on_leave = {}
    for lv in db.query(Leave).filter(Leave.status == "approved", Leave.start_date <= day, Leave.end_date >= day).all():
        on_leave[lv.usn] = {"type": lv.leave_type, "label": leaves_mod.LABEL[lv.leave_type],
                            "start_date": lv.start_date, "end_date": lv.end_date}
    out = []
    for sub in db.query(Subject).filter(Subject.teacher_id == u.id).order_by(Subject.code).all():
        rows = (db.query(Attendance, User).join(User, User.usn == Attendance.usn)
                .filter(Attendance.subject_id == sub.id).order_by(Attendance.usn).all())
        out.append({"code": sub.code, "name": sub.name, "date": day,
                    "students": [{"usn": a.usn, "name": st.name, "percent": a.percent,
                                  "leave": on_leave.get(a.usn)} for a, st in rows]})
    return out


@app.get("/notifications")
def notifications(u: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = (db.query(Notification).filter(Notification.user_id == u.id)
            .order_by(Notification.id.desc()).limit(50).all())
    return [{"id": n.id, "message": n.message, "created_at": n.created_at, "is_read": n.is_read}
            for n in rows]


# ------------------------------------------------------------------ admin / hackathons
@app.post("/admin/hackathons")
def add_hackathon(body: HackathonIn, _: User = Depends(require("hod", "coordinator")),
                  db: Session = Depends(get_db)):
    if body.end_date < body.start_date:
        raise HTTPException(400, "End date is before start date")
    h = Hackathon(**body.model_dump())
    db.add(h)
    db.commit()
    return {"id": h.id}


@app.get("/hackathons")
def list_hackathons(_: User = Depends(current_user), db: Session = Depends(get_db)):
    return db.query(Hackathon).order_by(Hackathon.start_date).all()


MAX_BROCHURE_BYTES = 15 * 1024 * 1024


async def _read_brochure(file: UploadFile) -> bytes:
    raw = await file.read()
    if not raw:
        raise HTTPException(400, "The file is empty")
    if len(raw) > MAX_BROCHURE_BYTES:
        raise HTTPException(413, "File is larger than 15 MB")
    if kind_of(raw) == "unknown":
        raise HTTPException(400, "Please upload a PDF or an image (PNG, JPG, WEBP)")
    return raw


def _extract_or_400(raw: bytes, filename: str) -> dict:
    try:
        return extract_hackathon_from_file(raw, filename)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/hackathons/preview-pdf")
async def preview_hackathon_pdf(
    file: UploadFile = File(...),
    _: User = Depends(require("student", "hod", "coordinator")),
):
    """Extract hackathon metadata from an uploaded PDF or image without saving yet."""
    raw = await _read_brochure(file)
    return _extract_or_400(raw, file.filename or "hackathon.pdf")


@app.post("/hackathons/from-pdf")
async def create_hackathon_from_pdf(
    file: UploadFile = File(...),
    name: Optional[str] = Form(None),
    organizer: Optional[str] = Form(None),
    start_date: Optional[date] = Form(None),
    end_date: Optional[date] = Form(None),
    semester: Optional[str] = Form(None),
    _: User = Depends(require("student", "hod", "coordinator")),
    db: Session = Depends(get_db),
):
    """Register an event from a brochure (PDF or image). Values typed by the person win over what was read."""
    raw = await _read_brochure(file)
    needs_read = not (name and name.strip() and start_date)
    meta = _extract_or_400(raw, file.filename or "hackathon.pdf") if needs_read else \
        {"name": "", "organizer": "", "start_date": None, "end_date": None, "semester": ""}
    if name and name.strip():
        meta["name"] = name.strip()
    if organizer and organizer.strip():
        meta["organizer"] = organizer.strip()
    if start_date:
        meta["start_date"] = start_date
        meta["end_date"] = end_date or (meta["end_date"] if meta.get("end_date") and meta["end_date"] >= start_date else start_date)
        meta["semester"] = (semester or "").strip() or _semester_for(start_date)
    elif end_date:
        meta["end_date"] = end_date
    if not meta.get("name"):
        raise HTTPException(400, "Event name is missing. Please type it in")
    if not meta.get("start_date"):
        raise HTTPException(400, "Event dates could not be read. Please enter the start and end date")
    if not meta.get("end_date"):
        meta["end_date"] = meta["start_date"]
    if meta["end_date"] < meta["start_date"]:
        raise HTTPException(400, "End date is before start date")
    if semester and semester.strip():
        meta["semester"] = semester.strip()

    ext = {"application/pdf": ".pdf", "image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}.get(media_type_of(raw), ".bin")
    stem = re.sub(r"[^\w\-. ]+", "_", (file.filename or "brochure").rsplit(".", 1)[0]) or "brochure"
    dest = BROCHURE_DIR / f"{meta['start_date']}_{stem}{ext}"
    dest.write_bytes(raw)

    h = Hackathon(
        name=meta["name"],
        organizer=meta["organizer"],
        start_date=meta["start_date"],
        end_date=meta["end_date"],
        semester=meta["semester"],
        brochure_path=str(dest),
    )
    db.add(h)
    db.commit()
    db.refresh(h)
    return {
        "id": h.id, "name": h.name, "organizer": h.organizer,
        "start_date": h.start_date, "end_date": h.end_date,
        "semester": h.semester, "brochure_ready": True,
    }


@app.get("/hackathons/{hackathon_id}/brochure")
def download_brochure(hackathon_id: int, _: User = Depends(current_user), db: Session = Depends(get_db)):
    h = db.get(Hackathon, hackathon_id)
    if not h or not h.brochure_path:
        raise HTTPException(404, "Brochure not uploaded")
    ext = Path(h.brochure_path).suffix or ".pdf"
    mt = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}.get(ext.lower(), "application/pdf")
    return FileResponse(h.brochure_path, media_type=mt,
                        filename=f"{h.name.replace(' ', '_')}_brochure{ext}")


@app.get("/staff")
def list_staff(_: User = Depends(require("teacher", "tg", "ca", "hod")), db: Session = Depends(get_db)):
    rows = db.query(User).filter(User.role.in_(["teacher", "tg", "ca", "hod"])).order_by(User.name).all()
    return [{"id": u.id, "name": u.name, "email": u.email, "role": u.role} for u in rows]


@app.post("/admin/attendance/upload")
async def upload_attendance(file: UploadFile = File(...), _: User = Depends(require("hod")),
                            db: Session = Depends(get_db)):
    """Excel columns (row 1 = header): usn | subject_code | percent"""
    done, errors, touched = attendance_sync.apply_rows(db, attendance_sync.rows_from_xlsx(await file.read()))
    attendance_sync.alert_low_attendance(db, touched)      # Attendance Watch Agent
    db.commit()
    return {"rows_saved": done, "errors": errors}


# ------------------------------------------------------------------ teams (student side)
@app.post("/teams")
def create_team(body: TeamIn, u: User = Depends(require("student")), db: Session = Depends(get_db)):
    h = db.get(Hackathon, body.hackathon_id)
    if not h:
        raise HTTPException(404, "Hackathon not found")
    clash = find_overlap(db, u.usn, h.start_date, h.end_date)
    if clash:
        raise HTTPException(409, f"You are already in team '{clash.name}' on overlapping dates")
    t = Team(name=body.name, leader_usn=u.usn, hackathon_id=h.id,
             start_date=h.start_date, end_date=h.end_date)
    db.add(t)
    db.flush()
    db.add(TeamMember(team_id=t.id, usn=u.usn, status="accepted"))
    db.commit()
    return team_view(db, t)


@app.post("/teams/{team_id}/invite")
def invite(team_id: int, body: InviteIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    t = need_leader(db, team_id, u)
    if t.status != "draft":
        raise HTTPException(409, "Team already submitted")
    usn = body.usn.strip().upper()
    stu = db.query(User).filter(User.usn == usn, User.role == "student").first()
    if not stu:
        raise HTTPException(404, f"No student with USN {usn}")
    clash = find_overlap(db, usn, t.start_date, t.end_date, exclude_team_id=t.id)
    if clash:
        raise HTTPException(409, f"{usn} is already in team '{clash.name}' on overlapping dates")
    m = db.query(TeamMember).filter_by(team_id=t.id, usn=usn).first()
    if m and m.status in ("invited", "accepted"):
        raise HTTPException(409, "Already invited")
    if m:
        m.status = "invited"
    else:
        db.add(TeamMember(team_id=t.id, usn=usn, status="invited"))
    wf.notify(db, stu.id, f"{u.name} invited you to team '{t.name}'")
    db.commit()
    return team_view(db, t)


@app.get("/me/invites")
def my_invites(u: User = Depends(require("student")), db: Session = Depends(get_db)):
    rows = (db.query(TeamMember, Team).join(Team, Team.id == TeamMember.team_id)
            .filter(TeamMember.usn == u.usn, TeamMember.status == "invited").all())
    return [{"team_id": t.id, "team": t.name, "leader_usn": t.leader_usn,
             "start_date": t.start_date, "end_date": t.end_date} for _, t in rows]


@app.post("/teams/{team_id}/respond")
def respond(team_id: int, body: RespondIn, u: User = Depends(require("student")),
            db: Session = Depends(get_db)):
    t = get_team(db, team_id)
    m = db.query(TeamMember).filter_by(team_id=t.id, usn=u.usn, status="invited").first()
    if not m:
        raise HTTPException(404, "No pending invite for you")
    if body.accept:
        clash = find_overlap(db, u.usn, t.start_date, t.end_date, exclude_team_id=t.id)
        if clash:
            raise HTTPException(409, f"Overlaps with your team '{clash.name}'")
        m.status = "accepted"
    else:
        m.status = "declined"
    leader = db.query(User).filter(User.usn == t.leader_usn).first()
    wf.notify(db, leader.id, f"{u.usn} {'accepted' if body.accept else 'declined'} team '{t.name}'")
    db.commit()
    return team_view(db, t)


@app.patch("/teams/{team_id}/dates")
def change_dates(team_id: int, body: DatesIn, u: User = Depends(current_user),
                 db: Session = Depends(get_db)):
    t = need_leader(db, team_id, u)
    if t.status in ("completed", "rejected"):
        raise HTTPException(409, f"Team is {t.status}")
    if body.end_date < body.start_date:
        raise HTTPException(400, "End date is before start date")
    try:
        wf.change_dates(db, t, body.start_date, body.end_date)
    except ValueError as e:
        db.rollback()
        raise HTTPException(409, str(e))
    db.commit()
    return team_view(db, t)


@app.post("/teams/{team_id}/submit")
def submit(team_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    t = need_leader(db, team_id, u)
    if t.status != "draft":
        raise HTTPException(409, "Already submitted")
    # still-pending invites are dropped on submit
    for m in db.query(TeamMember).filter_by(team_id=t.id, status="invited").all():
        m.status = "declined"
    wf.submit_team(db, t)
    log_audit(db, u, "Routing Agent", f"Submitted team '{t.name}' ({t.route or 'n/a'} route)",
              "team", t.id, f"Dates: {t.start_date} to {t.end_date}")
    steps = agents.trace_team_submission(db, u, t, wf.stages(t))
    db.commit()
    view = team_view(db, t)
    view["agent_trace"] = [agents.step_dict(x) for x in steps]
    return view


def can_view_team(db: Session, u: User, t: Team) -> bool:
    """Members, the people asked to approve, the mentors of members, HOD and coordinator."""
    if u.role in ("hod", "coordinator"):
        return True
    if u.role == "student":
        return db.query(TeamMember).filter(TeamMember.team_id == t.id, TeamMember.usn == u.usn).count() > 0
    if db.query(Approval).filter(Approval.team_id == t.id,
                                 (Approval.assignee_id == u.id) | (Approval.original_assignee_id == u.id)).count():
        return True
    usns = [m.usn for m in db.query(TeamMember).filter(TeamMember.team_id == t.id)]
    return db.query(User).filter(User.usn.in_(usns), (User.tg_id == u.id) | (User.ca_id == u.id)).count() > 0


@app.get("/teams/{team_id}")
def get_team_view(team_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    t = get_team(db, team_id)
    if not can_view_team(db, u, t):
        raise HTTPException(403, "You are not part of this request")
    return team_view(db, t)


@app.get("/me/teams")
def my_teams(u: User = Depends(require("student")), db: Session = Depends(get_db)):
    ts = (db.query(Team).join(TeamMember, TeamMember.team_id == Team.id)
          .filter(TeamMember.usn == u.usn, TeamMember.status.in_(["accepted", "rejected"])).all())
    return [team_view(db, t) for t in ts]


@app.get("/teams/{team_id}/letter")
def letter(team_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    t = get_team(db, team_id)
    if not can_view_team(db, u, t):
        raise HTTPException(403, "You are not part of this request")
    if not t.letter_path:
        raise HTTPException(404, "Letter not generated yet")
    return FileResponse(t.letter_path, media_type="application/pdf", filename=f"{t.name}-letter.pdf")


# ------------------------------------------------------------------ approvers
@app.get("/approvals/pending")
def pending(u: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = (db.query(Approval).filter(Approval.assignee_id == u.id,
                                      Approval.status.in_(["pending", "meet_in_person"])).all())
    out = []
    for a in rows:
        t = db.get(Team, a.team_id)
        out.append({"approval_id": a.id, "stage": a.stage, "status": a.status,
                    "subjects": a.subjects, "usns": a.usns,
                    "forwarded": a.original_assignee_id != a.assignee_id,
                    "team": team_view(db, t)})
    return out


@app.get("/approvals/history")
def approval_history(u: User = Depends(current_user), db: Session = Depends(get_db)):
    """Hackathon requests this person already handled (or that Autopilot cleared on their behalf)."""
    rows = (db.query(Approval).filter((Approval.assignee_id == u.id) | (Approval.original_assignee_id == u.id),
                                      Approval.status.notin_(["pending", "meet_in_person"]))
            .order_by(Approval.id.desc()).limit(50).all())
    out = []
    for a in rows:
        t = db.get(Team, a.team_id)
        out.append({"approval_id": a.id, "stage": a.stage, "status": a.status, "subjects": a.subjects,
                    "usns": a.usns, "comment": a.comment, "auto": (a.comment or "").startswith("[Autopilot]"),
                    "decided_at": a.decided_at.isoformat() + "Z" if a.decided_at else None,
                    "team": team_view(db, t)})
    return out


@app.post("/approvals/{approval_id}/decide")
def decide(approval_id: int, body: DecisionIn, u: User = Depends(current_user),
           db: Session = Depends(get_db)):
    a = db.get(Approval, approval_id)
    if not a:
        raise HTTPException(404, "Approval not found")
    if a.assignee_id != u.id:
        raise HTTPException(403, "This request is not assigned to you")
    if a.status not in ("pending", "meet_in_person"):
        raise HTTPException(409, f"Already {a.status}")
    if body.decision not in ("approve", "reject", "meet_in_person"):
        raise HTTPException(400, "decision must be approve, reject or meet_in_person")
    if body.decision == "reject" and not (body.comment or "").strip():
        raise HTTPException(400, "Please write the reason for rejecting, the student will see it")
    if body.decision == "meet_in_person" and a.stage not in ("hod", "tg", "ca"):
        raise HTTPException(400, "Only HOD, TG or CA can ask for an in-person meeting")
    t = db.get(Team, a.team_id)
    wf.decide(db, t, a, body.decision, body.comment, [x.upper() for x in body.reject_usns])
    log_audit(db, u, "Human Checkpoint Agent", f"{a.stage.upper()} decision: {body.decision}",
              "team", t.id, f"Team '{t.name}' -> status={t.status}. {body.comment}".strip())
    db.commit()
    return team_view(db, t)


@app.post("/teams/{team_id}/hod-override")
def hod_override(team_id: int, body: OverrideIn, u: User = Depends(require("hod")),
                 db: Session = Depends(get_db)):
    t = get_team(db, team_id)
    if t.status != "in_review":
        raise HTTPException(409, "Team is not under review")
    try:
        wf.hod_override(db, t, body.usn.upper())
    except ValueError as e:
        raise HTTPException(400, str(e))
    log_audit(db, u, "Policy Exception Agent", f"HOD Override for {body.usn.upper()}",
              "team", t.id, f"Cleared attendance/hackathon block on team '{t.name}'")
    db.commit()
    return team_view(db, t)


@app.post("/me/leave")
def leave(body: LeaveIn, u: User = Depends(require("teacher", "tg", "ca", "hod")),
          db: Session = Depends(get_db)):
    u.on_leave, u.substitute_id = body.on_leave, body.substitute_id
    wf.reroute_for_leave(db, u)
    db.commit()
    return {"on_leave": u.on_leave, "substitute_id": u.substitute_id}


# ------------------------------------------------------------------ certificates + coordinator
@app.post("/teams/{team_id}/certificates")
def upload_certificate(team_id: int, file: UploadFile = File(...), usn: Optional[str] = Form(None),
                       u: User = Depends(require("student")), db: Session = Depends(get_db)):
    t = get_team(db, team_id)
    if t.status != "approved":
        raise HTTPException(409, "Team is not approved yet")
    target = (usn or u.usn).upper()
    if target != u.usn and u.usn != t.leader_usn:
        raise HTTPException(403, "Only the leader can upload for someone else")
    if not db.query(TeamMember).filter_by(team_id=t.id, usn=target, status="accepted").first():
        raise HTTPException(404, "That USN is not an active member of this team")
    dest = CERT_DIR / f"team{t.id}_{target}_{file.filename.replace('/', '_')}"
    with open(dest, "wb") as f:
        shutil.copyfileobj(file.file, f)
    cert = db.query(Certificate).filter_by(team_id=t.id, usn=target).first()
    if cert:
        cert.filename, cert.path = file.filename, str(dest)
    else:
        db.add(Certificate(team_id=t.id, usn=target, filename=file.filename, path=str(dest)))
    chk = certs.verify(db, t, target, str(dest))      # Certificate Verification Agent
    autopilot.log(db, f"Certificate {'verified' if chk.verified else 'needs a human look'}: {target}", "team", t.id, chk.notes)
    completed = autopilot.try_complete_team(db, t)
    if not completed:
        for c in db.query(User).filter(User.role == "coordinator").all():
            wf.notify(db, c.id, f"Certificate uploaded: {target} ({t.name}). "
                                + ("Verified automatically." if chk.verified else chk.notes), push=False)
    db.commit()
    return {"ok": True, "verified": chk.verified, "notes": chk.notes, "team_completed": completed}


@app.get("/teams/{team_id}/certificates/{usn}")
def download_certificate(team_id: int, usn: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    if u.role == "student":
        member = db.query(TeamMember).filter_by(team_id=team_id, usn=u.usn).first()
        if not member:
            raise HTTPException(403, "Not in this team")
    cert = db.query(Certificate).filter_by(team_id=team_id, usn=usn.upper()).first()
    if not cert or not cert.path:
        raise HTTPException(404, "Certificate not found")
    return FileResponse(cert.path, filename=cert.filename or f"{usn}_certificate.pdf")


@app.get("/coordinator/teams")
def coordinator_teams(_: User = Depends(require("coordinator", "hod")), db: Session = Depends(get_db)):
    """Tracking page: every approved/completed team with members and certificate status."""
    out = []
    for t in db.query(Team).filter(Team.status.in_(["approved", "completed"])).all():
        v = team_view(db, t)
        certs = {c.usn for c in db.query(Certificate).filter_by(team_id=t.id)}
        v["members"] = [dict(m, certificate=m["usn"] in certs) for m in v["members"]
                        if m["status"] == "accepted"]
        out.append(v)
    return out


@app.post("/coordinator/teams/{team_id}/complete")
def complete(team_id: int, _: User = Depends(require("coordinator")), db: Session = Depends(get_db)):
    t = get_team(db, team_id)
    if t.status != "approved":
        raise HTTPException(409, "Team is not in approved state")
    have = {c.usn for c in db.query(Certificate).filter_by(team_id=t.id)}
    missing = [m.usn for m in wf.active_members(db, t) if m.usn not in have]
    if missing:
        raise HTTPException(409, f"Certificates missing for: {', '.join(missing)}")
    t.status = "completed"
    db.commit()
    return team_view(db, t)


# ------------------------------------------------------------------ HST-01 Multi-Agent Workflows


def _req_view(db: Session, r: InstitutionalRequest) -> dict:
    req_user = db.get(User, r.requester_id)
    assignee = db.get(User, r.assigned_to_id)
    return {
        "id": r.id,
        "category": r.category,
        "title": r.title,
        "description": r.description,
        "amount": r.amount,
        "policy_matched": r.policy_matched,
        "status": r.status,
        "decision_comment": r.decision_comment,
        "created_at": r.created_at,
        "decided_at": r.decided_at,
        "requester_name": req_user.name if req_user else None,
        "requester_usn": req_user.usn if req_user else None,
        "assigned_to_id": r.assigned_to_id,
        "assigned_to_name": assignee.name if assignee else None,
        "assigned_to_role": assignee.role if assignee else None,
    }


@app.get("/policies")
def list_policies(_: User = Depends(current_user), db: Session = Depends(get_db)):
    policy_store.ensure_default_policies(db)
    db.commit()
    return policy_store.policy_summaries(db)


@app.get("/policies/search")
def search_policies(q: str, category: Optional[str] = None, _: User = Depends(current_user),
                    db: Session = Depends(get_db)):
    """Shows exactly what the Policy Retrieval Agent would retrieve for a piece of text."""
    policy_store.ensure_default_policies(db)
    db.commit()
    return policy_store.retrieve(db, q, category, k=5)


@app.post("/admin/policies")
async def upload_policy(code: str = Form(...), title: str = Form(...), category: str = Form(...),
                        text: Optional[str] = Form(None), file: Optional[UploadFile] = File(None),
                        u: User = Depends(require("hod")), db: Session = Depends(get_db)):
    """HOD adds a policy (text or PDF/txt file). Same code again = next version; old clauses are kept inactive."""
    if category not in ("event_permission", "student_grievance", "purchase_approval"):
        raise HTTPException(400, "category must be event_permission, student_grievance or purchase_approval")
    body, source = (text or "").strip(), "typed text"
    if file is not None:
        raw = await file.read()
        source = file.filename or "upload"
        if source.lower().endswith(".pdf"):
            import pdfplumber
            try:
                with pdfplumber.open(io.BytesIO(raw)) as pdf:
                    body = "\n".join((pg.extract_text() or "") for pg in pdf.pages)
            except Exception:
                raise HTTPException(400, "Could not read that PDF")
        else:
            body = raw.decode("utf-8", errors="ignore")
    if len(body.strip()) < 30:
        raise HTTPException(400, "Policy text is empty or too short")
    version = policy_store.add_policy(db, code.strip().upper(), title.strip(), category, body, source)
    log_audit(db, u, "Policy Retrieval Agent", f"Policy {code.strip().upper()} v{version} published",
              "policy", None, f"{title} ({source})")
    db.commit()
    return next(p for p in policy_store.policy_summaries(db) if p["id"] == code.strip().upper())


@app.get("/requests/{req_id}/insights")
def request_insights(req_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    """Reviewer Copilot brief + Auditor second opinion. Visible to the reviewer, HOD and coordinator only."""
    r = db.get(InstitutionalRequest, req_id)
    if not r:
        raise HTTPException(404, "Request not found")
    if u.role == "student" or (u.role not in ("hod", "coordinator") and r.assigned_to_id != u.id):
        raise HTTPException(403, "Only the assigned reviewer can see the AI brief")
    import json as _json
    rows = db.query(AgentInsight).filter(AgentInsight.request_id == req_id).order_by(AgentInsight.id).all()
    return [{"agent": i.agent, "summary": i.summary, "suggestion": i.suggestion, "confidence": i.confidence,
             "flags": _json.loads(i.flags or "[]"), "citations": _json.loads(i.citations or "[]"),
             "source": i.source, "needs_attention": i.needs_attention} for i in rows]


@app.post("/requests")
def create_institutional_request(body: RequestIn, u: User = Depends(current_user),
                                 db: Session = Depends(get_db)):
    """Runs the multi-agent pipeline: Intake -> Classification -> Policy -> Eligibility -> Routing -> Notification."""
    if not body.title.strip() or not body.description.strip():
        raise HTTPException(400, "Title and description are required")
    ctx = agents.orchestrator.handle_request(db, u, body.title, body.description, body.amount, body.category)
    if ctx.request is None:
        db.rollback()
        raise HTTPException(503, "No reviewer is configured for this request")
    db.commit()
    view = _req_view(db, ctx.request)
    view["agent_trace"] = [agents.step_dict(x) for x in ctx.steps]
    return view


@app.get("/requests/{req_id}/trace")
def request_trace(req_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    r = db.get(InstitutionalRequest, req_id)
    if not r:
        raise HTTPException(404, "Request not found")
    if u.role == "student" and r.requester_id != u.id:
        raise HTTPException(403, "Not your request")
    rows = (db.query(AuditLog).filter(AuditLog.entity_type == "request", AuditLog.entity_id == req_id)
            .order_by(AuditLog.id).all())
    return [_audit_view(a) for a in rows]


@app.get("/requests")
def list_institutional_requests(u: User = Depends(current_user), db: Session = Depends(get_db)):
    if u.role == "student":
        rows = (db.query(InstitutionalRequest)
                .filter(InstitutionalRequest.requester_id == u.id)
                .order_by(InstitutionalRequest.id.desc()).all())
    elif u.role in ("hod", "coordinator"):
        rows = db.query(InstitutionalRequest).order_by(InstitutionalRequest.id.desc()).all()
    else:
        rows = (db.query(InstitutionalRequest)
                .filter((InstitutionalRequest.assigned_to_id == u.id) | (InstitutionalRequest.requester_id == u.id))
                .order_by(InstitutionalRequest.id.desc()).all())
    return [_req_view(db, r) for r in rows]


@app.post("/requests/{req_id}/decide")
def decide_institutional_request(req_id: int, body: RequestDecisionIn,
                                 u: User = Depends(require("teacher", "tg", "ca", "hod", "coordinator")),
                                 db: Session = Depends(get_db)):
    r = db.get(InstitutionalRequest, req_id)
    if not r:
        raise HTTPException(404, "Request not found")
    if r.assigned_to_id != u.id and u.role != "hod":
        raise HTTPException(403, "This request is not assigned to you")
    if body.decision not in ("approve", "reject", "meet_in_person"):
        raise HTTPException(400, "decision must be approve, reject or meet_in_person")
    if r.status in ("approved", "rejected"):
        raise HTTPException(409, f"Already {r.status}")
    if body.decision == "reject" and not (body.comment or "").strip():
        raise HTTPException(400, "Please write the reason for rejecting, the student will see it")
    r.status = {"approve": "approved", "reject": "rejected", "meet_in_person": "meet_in_person"}[body.decision]
    r.decision_comment = body.comment
    r.decided_at = datetime.utcnow()
    log_audit(db, u, "Human Checkpoint Agent", f"Request #{r.id} -> {r.status}",
              "request", r.id, f"{r.title}. {body.comment}".strip())
    wf.notify(db, r.requester_id, f"Your {r.category.replace('_', ' ')} '{r.title}' was marked {r.status}.")
    db.commit()
    return _req_view(db, r)


def _audit_view(a: AuditLog) -> dict:
    return {"id": a.id, "actor_name": a.actor_name, "agent_name": a.agent_name, "action": a.action,
            "entity_type": a.entity_type, "entity_id": a.entity_id, "details": a.details,
            "created_at": a.created_at}


@app.get("/audit-logs")
def list_audit_logs(agent: Optional[str] = None, u: User = Depends(current_user),
                    db: Session = Depends(get_db)):
    q = db.query(AuditLog)
    if u.role == "student":      # students only see the trail of their own requests and teams
        my_reqs = [r.id for r in db.query(InstitutionalRequest.id).filter(InstitutionalRequest.requester_id == u.id)]
        my_teams = [t.id for (t,) in db.query(TeamMember.team_id).filter(TeamMember.usn == u.usn)]
        q = q.filter(((AuditLog.entity_type == "request") & AuditLog.entity_id.in_(my_reqs or [-1])) |
                     ((AuditLog.entity_type == "team") & AuditLog.entity_id.in_(my_teams or [-1])))
    if agent:
        q = q.filter(AuditLog.agent_name == agent)
    return [_audit_view(a) for a in q.order_by(AuditLog.id.desc()).limit(100).all()]


# ------------------------------------------------------------------ agents
@app.get("/agents")
def agent_overview(u: User = Depends(current_user), db: Session = Depends(get_db)):
    """Roster of agents with how many actions each has taken and when it last acted."""
    out = []
    for a in agents.AGENT_ROSTER:
        n = db.query(AuditLog).filter(AuditLog.agent_name == a["name"]).count()
        last = (db.query(AuditLog).filter(AuditLog.agent_name == a["name"])
                .order_by(AuditLog.id.desc()).first())
        out.append({**a, "actions": n, "last_active": last.created_at if last else None})
    return out


@app.post("/agents/sweep")
def agent_sweep(u: User = Depends(require("hod", "coordinator")), db: Session = Depends(get_db)):
    """Manually trigger the Escalation Agent (it also runs automatically in the background)."""
    steps = agents.run_escalation_sweep(db) + chaser.run_chaser_sweep(db)
    db.commit()
    return [agents.step_dict(x) for x in steps]
