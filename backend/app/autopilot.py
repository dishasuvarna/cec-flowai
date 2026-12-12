"""Autopilot Agent: clears routine decisions so people only see the cases that need judgement.

Guard rails (all rule based, never the LLM alone):
  * every automatic decision is written to the audit log as "Auto-..." by the Autopilot Agent, which is also
    how the automation rate is measured
  * anything flagged (low attendance, hackathon limit, missing quotation, prompt injection, low confidence,
    an Auditor concern, a slow in-person route) is left for a person
  * grievances are never decided automatically
  * HOD sign-off stays human unless the HOD switches autopilot to "full"
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy.orm import Session

from . import settings_store
from .models import Approval, AuditLog, Certificate, CertificateCheck, Leave, Team, TeamMember, User
from .notify import notify, notify_usn

AGENT = "Autopilot Agent"
MIN_CLASSIFICATION_CONFIDENCE = 0.75


def mode(db: Session) -> str:
    return settings_store.get(db, "autopilot")


def log(db: Session, action: str, entity_type: str, entity_id: Optional[int], details: str = ""):
    db.add(AuditLog(actor_id=None, actor_name="System", agent_name=AGENT, action=action,
                    entity_type=entity_type, entity_id=entity_id, details=details))


# ------------------------------------------------------------------ institutional requests
def decide_request(ctx) -> tuple[bool, str]:
    """Returns (auto_approve, reason). `ctx` is the agents.Context after the Copilot and Auditor ran."""
    db = ctx.db
    m = mode(db)
    if m == "off":
        return False, "Autopilot is off"
    if ctx.category == "student_grievance":
        return False, "Grievances are always decided by a person"
    if ctx.auditor_flags:
        return False, f"Auditor raised {len(ctx.auditor_flags)} concern(s)"
    cp = ctx.copilot or {}
    if cp.get("suggestion") != "approve":
        return False, f"Copilot suggests {str(cp.get('suggestion', 'review')).replace('_', ' ')}"
    if ctx.confidence < MIN_CLASSIFICATION_CONFIDENCE:
        return False, f"Classification confidence {round(ctx.confidence * 100)}% is below {round(MIN_CLASSIFICATION_CONFIDENCE * 100)}%"
    if not ctx.citations:
        return False, "No policy clause to cite"
    cite = f"{ctx.citations[0]['code']} cl.{ctx.citations[0]['clause_no']}"
    if ctx.category == "purchase_approval":
        limit = settings_store.get(db, "purchase_auto_limit")
        amt = ctx.amount or 0
        if amt <= 0:
            return False, "No amount given"
        if amt > limit:
            return False, f"Rs.{amt:g} is above the auto-approval limit of Rs.{limit:g}"
        return True, f"Rs.{amt:g} is within the Rs.{limit:g} auto limit, quotation mentioned, no concerns ({cite})"
    if ctx.category == "event_permission":
        if not any(f.startswith("Attendance: all") for f in ctx.facts):
            return False, "Attendance eligibility could not be confirmed"
        return True, f"Attendance clear and no concerns ({cite})"
    return False, "Category not eligible"


def apply_request_decision(ctx, reason: str):
    r = ctx.request
    r.status = "approved"
    r.decision_comment = f"[Autopilot] {reason}"
    r.decided_at = datetime.utcnow()
    log(ctx.db, f"Auto-approved request #{r.id}", "request", r.id, f"{r.title}. {reason}")
    notify(ctx.db, r.requester_id, f"Your {r.category.replace('_', ' ')} '{r.title}' was approved automatically. {reason}")
    if ctx.assignee:
        notify(ctx.db, ctx.assignee.id, f"Autopilot approved '{r.title}' for you. You can reopen it if needed.",
               push=False)


def reopen_request(db: Session, r, user: User):
    """A person takes back an automatic approval (reviewer or HOD)."""
    if r.status != "approved" or not (r.decision_comment or "").startswith("[Autopilot]"):
        raise ValueError("Only automatic approvals can be reopened")
    r.status, r.decided_at = "pending", None
    r.decision_comment = f"Reopened by {user.name}"
    log(db, f"Request #{r.id} reopened by {user.name}", "request", r.id, "Automatic approval taken back")
    notify(db, r.requester_id, f"Your request '{r.title}' was reopened for a manual review.")


# ------------------------------------------------------------------ hackathon team stages
def _stage_is_auto(db: Session, team: Team, stage: str) -> bool:
    m = mode(db)
    if m == "off" or team.route != "fast":      # slow route means an in-person meeting, never automatic
        return False
    if stage in ("subject", "tg", "ca"):
        return True
    if stage == "hod" and m == "full":
        # a clean team only: nobody was blocked or needed a meeting
        return not db.query(TeamMember).filter(TeamMember.team_id == team.id,
                                               TeamMember.status == "rejected").count()
    return False


def will_auto(db: Session, team: Team, stage: str) -> bool:
    return _stage_is_auto(db, team, stage)


def run_team_stage(db: Session, team: Team):
    """Called by the workflow right after a stage's approvals were created."""
    from . import workflow as wf
    stage = wf.current_stage(team)
    if not _stage_is_auto(db, team, stage):
        return
    pend = db.query(Approval).filter(Approval.team_id == team.id, Approval.stage == stage,
                                     Approval.status == "pending").all()
    if not pend:
        return
    why = "all members meet the attendance and hackathon rules, fast route"
    log(db, f"Auto-approved {stage.upper()} stage", "team", team.id,
        f"Team '{team.name}': {len(pend)} approval(s) cleared; {why}")
    for ap in pend:
        # the human approver is told, but nothing waits on them
        notify(db, ap.assignee_id, f"Autopilot approved the {stage.upper()} stage for team '{team.name}' ({why}).",
               push=False)
        wf.decide(db, team, ap, "approve", f"[Autopilot] {why}", [])


# ------------------------------------------------------------------ leave
def review_leave(db: Session, lv: Leave) -> tuple[bool, str]:
    if mode(db) == "off":
        return False, "Autopilot is off"
    days = (lv.end_date - lv.start_date).days + 1
    if lv.leave_type == "sick":
        limit = settings_store.get(db, "sick_leave_auto_days")
        if days > limit:
            return False, f"{days} days is above the {limit}-day auto limit"
        if not lv.doc_path:
            return False, "No medical certificate attached"
        return True, f"{days}-day sick leave with a medical certificate attached"
    team = (db.query(Team).join(TeamMember, TeamMember.team_id == Team.id)
            .filter(TeamMember.usn == lv.usn, TeamMember.status == "accepted",
                    Team.status.in_(["in_review", "approved", "completed"]),
                    Team.start_date <= lv.start_date, Team.end_date >= lv.end_date).first())
    if team:
        return True, f"dates fall inside hackathon team '{team.name}'"
    return False, "Function leave is not linked to an approved event"


# ------------------------------------------------------------------ certificates -> completion
def try_complete_team(db: Session, team: Team) -> bool:
    """When every active member's certificate is verified, the team completes without the coordinator."""
    from . import workflow as wf
    if mode(db) == "off" or team.status != "approved":
        return False
    for m in wf.active_members(db, team):
        if not db.query(Certificate).filter_by(team_id=team.id, usn=m.usn).first():
            return False
        chk = (db.query(CertificateCheck).filter_by(team_id=team.id, usn=m.usn)
               .order_by(CertificateCheck.id.desc()).first())
        if not chk or not chk.verified:
            return False
    team.status = "completed"
    log(db, "Auto-completed team", "team", team.id, f"Team '{team.name}': every certificate verified")
    for m in wf.active_members(db, team):
        notify_usn(db, m.usn, f"Team '{team.name}' is complete. All certificates were verified.")
    for c in db.query(User).filter(User.role == "coordinator").all():
        notify(db, c.id, f"Team '{team.name}' was completed automatically (all certificates verified).", push=False)
    return True
