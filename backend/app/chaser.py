"""Chaser Agent: follows up so nothing stalls. Runs inside the background sweep (and POST /agents/sweep).

Every nudge is de-duplicated per 24 hours through the audit log, so running the sweep often is safe.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import List, Optional

from sqlalchemy.orm import Session

from .agents import Step
from .models import (Approval, AuditLog, Certificate, Hackathon, Leave, Team, TeamMember, User)
from .notify import notify, notify_usn

AGENT = "Chaser Agent"
INVITE_NUDGE_HOURS = 24
LEAVE_NUDGE_HOURS = 24
CERT_NUDGE_DAYS = 2        # after the event ends, remind the student
CERT_ESCALATE_DAYS = 7     # then tell the coordinator
DRAFT_WARN_DAYS = 3        # event starts within this many days and the team is still a draft


def _already(db: Session, entity_type: str, entity_id: int, key: str, now: datetime, hours: int = 24) -> bool:
    return db.query(AuditLog).filter(
        AuditLog.agent_name == AGENT, AuditLog.entity_type == entity_type, AuditLog.entity_id == entity_id,
        AuditLog.action == key, AuditLog.created_at > now - timedelta(hours=hours)).first() is not None


def _record(db: Session, steps: List[Step], entity_type: str, entity_id: int, key: str, detail: str,
            now: Optional[datetime] = None):
    s = Step(AGENT, key, detail, status="warn")
    db.add(AuditLog(actor_id=None, actor_name="System", agent_name=AGENT, action=key, entity_type=entity_type,
                    entity_id=entity_id, details=detail, created_at=now or datetime.utcnow()))
    steps.append(s)


def run_chaser_sweep(db: Session, now: Optional[datetime] = None) -> List[Step]:
    now = now or datetime.utcnow()
    steps: List[Step] = []

    # 1. invited teammates who have not answered
    for m in db.query(TeamMember).filter(TeamMember.status == "invited").all():
        t = db.get(Team, m.team_id)
        if not t or t.status != "draft" or now - t.created_at < timedelta(hours=INVITE_NUDGE_HOURS):
            continue
        key = f"Nudged {m.usn} to answer team invite"
        if _already(db, "team", t.id, key, now):
            continue
        notify_usn(db, m.usn, f"Reminder: you were invited to team '{t.name}'. Please accept or decline.")
        _record(db, steps, "team", t.id, key, f"Team '{t.name}' invite pending since {t.created_at:%d-%m %H:%M}", now)

    # 2. draft teams whose event is close
    for t in db.query(Team).filter(Team.status == "draft").all():
        days = (t.start_date - now.date()).days
        if not (0 <= days <= DRAFT_WARN_DAYS):
            continue
        key = "Warned leader: event is close, team not submitted"
        if _already(db, "team", t.id, key, now):
            continue
        notify_usn(db, t.leader_usn, f"Team '{t.name}' is still a draft and the event starts in {days} day(s). "
                                     f"Submit it now so approvals can finish in time.")
        _record(db, steps, "team", t.id, key, f"Team '{t.name}' starts {t.start_date:%d-%m-%Y}", now)

    # 3. approved teams whose event ended: certificates
    for t in db.query(Team).filter(Team.status == "approved").all():
        ended = (now.date() - t.end_date).days
        if ended < CERT_NUDGE_DAYS:
            continue
        have = {c.usn for c in db.query(Certificate).filter_by(team_id=t.id)}
        missing = [m.usn for m in db.query(TeamMember).filter_by(team_id=t.id, status="accepted") if m.usn not in have]
        if not missing:
            continue
        key = "Reminded members to upload certificates"
        if not _already(db, "team", t.id, key, now):
            for usn in missing:
                notify_usn(db, usn, f"Please upload your certificate for '{t.name}' (event ended {t.end_date:%d-%m-%Y}).")
            _record(db, steps, "team", t.id, key, f"{len(missing)} certificate(s) missing for '{t.name}'", now)
        if ended >= CERT_ESCALATE_DAYS:
            key = "Told coordinator about missing certificates"
            if not _already(db, "team", t.id, key, now):
                for c in db.query(User).filter(User.role == "coordinator").all():
                    notify(db, c.id, f"{len(missing)} certificate(s) still missing for '{t.name}' "
                                     f"({ended} days after the event): {', '.join(missing)}")
                _record(db, steps, "team", t.id, key, f"{ended} days after the event, still missing: {', '.join(missing)}", now)

    # 4. leave requests nobody has looked at
    for lv in db.query(Leave).filter(Leave.status == "pending", Leave.assigned_to_id.isnot(None)).all():
        if now - lv.created_at < timedelta(hours=LEAVE_NUDGE_HOURS):
            continue
        key = f"Nudged reviewer about leave #{lv.id}"
        if _already(db, "leave", lv.id, key, now):
            continue
        notify(db, lv.assigned_to_id, f"Reminder: {lv.leave_type} leave for {lv.usn} "
                                      f"({lv.start_date:%d-%m} to {lv.end_date:%d-%m}) is waiting for you.")
        _record(db, steps, "leave", lv.id, key, f"Pending since {lv.created_at:%d-%m %H:%M}", now)
    return steps
