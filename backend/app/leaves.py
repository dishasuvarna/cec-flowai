"""Sick leave and function (on-duty) leave.

* Sick leave goes to the student's TG (then CA, then HOD).
* Function leave (college function, event) goes to the CA (then TG, then HOD).
* Both honour a reviewer's own leave (forwarded to the substitute / HOD).
* An approved hackathon team creates an approved function leave for every active member automatically.
* Approved leaves are shown to the subject teachers next to the attendance, and notify them.
Leave never edits the stored attendance percentages: it is shown beside them.
"""
from __future__ import annotations

import shutil
from datetime import date, datetime
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from . import autopilot
from .agents import effective_user
from .config import LEAVE_DIR
from .db import get_db
from .models import Attendance, AuditLog, Leave, Subject, Team, User
from .notify import notify
from .security import current_user, require

router = APIRouter()
LABEL = {"sick": "Sick leave", "function": "Function leave"}


class LeaveDecisionIn(BaseModel):
    decision: str            # approve | reject
    comment: str = ""


def _audit(db: Session, actor: Optional[User], agent: str, action: str, lv: Leave, details: str = ""):
    db.add(AuditLog(actor_id=actor.id if actor else None, actor_name=actor.name if actor else "System",
                    agent_name=agent, action=action, entity_type="leave", entity_id=lv.id, details=details))


def pick_reviewer(db: Session, student: User, leave_type: str):
    order = [student.tg_id, student.ca_id] if leave_type == "sick" else [student.ca_id, student.tg_id]
    first = next((db.get(User, i) for i in order if i), None)
    hod = db.query(User).filter(User.role == "hod").first()
    target = first or hod
    final = effective_user(db, target)
    why = ("TG" if leave_type == "sick" else "CA") + " first" if first else "no TG/CA assigned, HOD"
    if final and target and final.id != target.id:
        why += f"; {target.name} is on leave, forwarded to {final.name}"
    return final, why


def view(db: Session, lv: Leave) -> dict:
    st = db.query(User).filter(User.usn == lv.usn).first()
    a = db.get(User, lv.assigned_to_id) if lv.assigned_to_id else None
    return {"id": lv.id, "usn": lv.usn, "student_name": st.name if st else None, "leave_type": lv.leave_type,
            "label": LABEL.get(lv.leave_type, lv.leave_type), "reason": lv.reason,
            "start_date": lv.start_date, "end_date": lv.end_date, "status": lv.status,
            "assigned_to_name": a.name if a else None, "decision_comment": lv.decision_comment,
            "has_document": bool(lv.doc_path), "source": lv.source, "created_at": lv.created_at}


def _overlaps(db: Session, usn: str, start: date, end: date, leave_type: str):
    return (db.query(Leave).filter(Leave.usn == usn, Leave.leave_type == leave_type,
                                   Leave.status.in_(["pending", "approved"]),
                                   Leave.start_date <= end, Leave.end_date >= start).first())


def notify_subject_teachers(db: Session, lv: Leave):
    """Tell every teacher who has this student's attendance that the student is on approved leave."""
    ids = {sub.teacher_id for (sid,) in db.query(Attendance.subject_id).filter(Attendance.usn == lv.usn).distinct()
           for sub in [db.get(Subject, sid)] if sub and sub.teacher_id}
    st = db.query(User).filter(User.usn == lv.usn).first()
    msg = (f"{LABEL[lv.leave_type]} approved: {st.name if st else lv.usn} ({lv.usn}) "
           f"{lv.start_date:%d-%m-%Y} to {lv.end_date:%d-%m-%Y}")
    for tid in ids:
        notify(db, effective_user(db, db.get(User, tid)).id if db.get(User, tid) else None, msg)


# ---- called by the hackathon workflow
def remove_team_leave(db: Session, team: Team):
    db.query(Leave).filter(Leave.team_id == team.id, Leave.source == "hackathon").delete()


def sync_function_leave(db: Session, team: Team):
    """Approved team -> approved function leave for each active member, for the team's dates."""
    from .models import TeamMember
    remove_team_leave(db, team)
    for m in db.query(TeamMember).filter(TeamMember.team_id == team.id, TeamMember.status == "accepted").all():
        st = db.query(User).filter(User.usn == m.usn).first()
        if not st:
            continue
        lv = Leave(usn=m.usn, requester_id=st.id, leave_type="function", reason=f"Hackathon: {team.name}",
                   start_date=team.start_date, end_date=team.end_date, status="approved", source="hackathon",
                   team_id=team.id, decided_at=datetime.utcnow(), decision_comment="Auto-approved with the team")
        db.add(lv)
        db.flush()
        _audit(db, None, "Policy Exception Agent", "Function leave created from approved hackathon team", lv, team.name)
        notify(db, st.id, f"Function leave recorded for {team.start_date:%d-%m-%Y} to {team.end_date:%d-%m-%Y} (team '{team.name}')")
        notify_subject_teachers(db, lv)


# ---- endpoints
@router.post("/leaves")
async def apply_leave(leave_type: str = Form(...), start_date: date = Form(...), end_date: date = Form(...),
                      reason: str = Form(""), file: Optional[UploadFile] = File(None),
                      u: User = Depends(require("student")), db: Session = Depends(get_db)):
    if leave_type not in LABEL:
        raise HTTPException(400, "leave_type must be sick or function")
    if end_date < start_date:
        raise HTTPException(400, "End date is before start date")
    if (end_date - start_date).days > 30:
        raise HTTPException(400, "A leave request can cover at most 31 days")
    if len(reason.strip()) < 5:
        raise HTTPException(400, "Please give a reason")
    clash = _overlaps(db, u.usn, start_date, end_date, leave_type)
    if clash:
        raise HTTPException(409, f"You already have {LABEL[leave_type].lower()} on overlapping dates "
                                 f"({clash.start_date:%d-%m-%Y} to {clash.end_date:%d-%m-%Y})")
    reviewer, why = pick_reviewer(db, u, leave_type)
    if not reviewer:
        raise HTTPException(503, "No reviewer is configured")
    lv = Leave(usn=u.usn, requester_id=u.id, leave_type=leave_type, reason=reason.strip(),
               start_date=start_date, end_date=end_date, assigned_to_id=reviewer.id)
    db.add(lv)
    db.flush()
    if file is not None and file.filename:
        ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else "bin"
        if ext not in ("pdf", "jpg", "jpeg", "png"):
            raise HTTPException(400, "Attach a PDF, JPG or PNG")
        path = LEAVE_DIR / f"leave_{lv.id}.{ext}"
        with open(path, "wb") as f:
            shutil.copyfileobj(file.file, f)
        lv.doc_path = str(path)
    _audit(db, u, "Routing Agent", f"{LABEL[leave_type]} routed to {reviewer.name}", lv, why)
    auto, auto_why = autopilot.review_leave(db, lv)
    if auto:
        lv.status, lv.decided_at = "approved", datetime.utcnow()
        lv.decision_comment = f"[Autopilot] {auto_why}"
        autopilot.log(db, f"Auto-approved {LABEL[leave_type].lower()} #{lv.id}", "leave", lv.id,
                      f"{u.name} ({u.usn}): {auto_why}")
        notify(db, u.id, f"Your {LABEL[leave_type].lower()} was approved automatically ({auto_why}).")
        notify(db, reviewer.id, f"Autopilot approved {LABEL[leave_type].lower()} for {u.name} ({u.usn}), "
                                f"{start_date:%d-%m-%Y} to {end_date:%d-%m-%Y}. {auto_why}.", push=False)
        notify_subject_teachers(db, lv)
    else:
        notify(db, reviewer.id, f"New {LABEL[leave_type].lower()} request from {u.name} ({u.usn}), "
                                f"{start_date:%d-%m-%Y} to {end_date:%d-%m-%Y}")
        notify(db, u.id, f"Your {LABEL[leave_type].lower()} request was sent to {reviewer.name}.")
    db.commit()
    return view(db, lv)


@router.get("/leaves")
def list_leaves(u: User = Depends(current_user), db: Session = Depends(get_db)):
    q = db.query(Leave)
    if u.role == "student":
        q = q.filter(Leave.usn == u.usn)
    elif u.role in ("hod", "coordinator"):
        pass
    else:
        q = q.filter(Leave.assigned_to_id == u.id)
    return [view(db, x) for x in q.order_by(Leave.id.desc()).limit(200).all()]


@router.post("/leaves/{leave_id}/decide")
def decide_leave(leave_id: int, body: LeaveDecisionIn,
                 u: User = Depends(require("teacher", "tg", "ca", "hod")), db: Session = Depends(get_db)):
    lv = db.get(Leave, leave_id)
    if not lv:
        raise HTTPException(404, "Leave not found")
    if lv.assigned_to_id != u.id and u.role != "hod":
        raise HTTPException(403, "This leave is not assigned to you")
    if lv.status != "pending":
        raise HTTPException(409, f"Already {lv.status}")
    if body.decision not in ("approve", "reject"):
        raise HTTPException(400, "decision must be approve or reject")
    lv.status = "approved" if body.decision == "approve" else "rejected"
    lv.decision_comment, lv.decided_at = body.comment, datetime.utcnow()
    _audit(db, u, "Human Checkpoint Agent", f"{LABEL[lv.leave_type]} #{lv.id} -> {lv.status}", lv, body.comment)
    notify(db, lv.requester_id, f"Your {LABEL[lv.leave_type].lower()} was {lv.status}."
                                + (f" Remark: {body.comment}" if body.comment else ""))
    if lv.status == "approved":
        notify_subject_teachers(db, lv)
    db.commit()
    return view(db, lv)


@router.get("/leaves/{leave_id}/document")
def leave_document(leave_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    lv = db.get(Leave, leave_id)
    if not lv or not lv.doc_path:
        raise HTTPException(404, "No document")
    if u.role == "student" and lv.usn != u.usn:
        raise HTTPException(403, "Not your leave")
    if u.role not in ("student", "hod", "coordinator") and lv.assigned_to_id != u.id:
        raise HTTPException(403, "Not assigned to you")
    return FileResponse(lv.doc_path)
