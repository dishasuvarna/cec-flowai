"""Digest Agent: one short summary per person per day instead of many pings."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import List, Optional

from sqlalchemy.orm import Session

from . import settings_store
from .agents import Step, log_step
from .models import Approval, AuditLog, InstitutionalRequest, Leave, User
from .notify import notify

AGENT = "Digest Agent"


def build_for(db: Session, user: User, now: Optional[datetime] = None) -> Optional[str]:
    """Returns the digest text, or None when the person has nothing waiting (no empty emails)."""
    now = now or datetime.utcnow()
    parts = []
    n = db.query(Approval).filter(Approval.assignee_id == user.id, Approval.status.in_(["pending", "meet_in_person"])).count()
    if n:
        parts.append(f"{n} hackathon approval(s)")
    n = db.query(InstitutionalRequest).filter(InstitutionalRequest.assigned_to_id == user.id,
                                              InstitutionalRequest.status.in_(["pending", "meet_in_person"])).count()
    if n:
        parts.append(f"{n} request(s)")
    n = db.query(Leave).filter(Leave.assigned_to_id == user.id, Leave.status == "pending").count()
    if n:
        parts.append(f"{n} leave request(s)")
    if not parts:
        return None
    text = "Waiting for you: " + ", ".join(parts) + "."
    if user.role in ("hod", "coordinator"):
        since = now - timedelta(hours=24)
        auto = db.query(AuditLog).filter(AuditLog.agent_name == "Autopilot Agent", AuditLog.action.like("Auto-%"),
                                         AuditLog.created_at > since).count()
        if auto:
            text += f" Autopilot cleared {auto} routine item(s) in the last 24 hours."
    return text


def run_daily_digest(db: Session, now: Optional[datetime] = None, force: bool = False) -> List[Step]:
    now = now or datetime.utcnow()
    if not force and now.hour != settings_store.get(db, "digest_hour_utc"):
        return []
    steps: List[Step] = []
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    for u in db.query(User).filter(User.role != "student").all():
        if not force and db.query(AuditLog).filter(AuditLog.agent_name == AGENT, AuditLog.entity_type == "user",
                                                    AuditLog.entity_id == u.id, AuditLog.created_at >= start).first():
            continue
        text = build_for(db, u, now)
        if not text:
            continue
        notify(db, u.id, text, subject="FlowAI daily summary")
        s = Step(AGENT, f"Sent daily summary to {u.name}", text)
        log_step(db, None, s, "user", u.id)
        steps.append(s)
    return steps
