"""Multi-agent automation layer.

Every agent has ONE job. It reads a shared Context, does its work, and returns a Step
(what it did, how confident it is, how long it took). The Orchestrator runs agents in a fixed
order, stops the pipeline if an agent halts it, and writes every Step to the audit log so the
whole decision trail can be replayed in the UI.

Agents are deterministic (rules + keyword scoring) so they are fast, testable and explainable.
To plug in an LLM later, only ClassificationAgent.run needs to change.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Callable, List, Optional

from sqlalchemy.orm import Session

from .config import ATTENDANCE_MIN, MAX_HACKATHONS_PER_SEM
from .models import (Approval, Attendance, AuditLog, Hackathon, InstitutionalRequest, Team,
                     TeamMember, User)
from .notify import notify

# --------------------------------------------------------------------------- policies
POLICIES = [
    {
        "id": "POL-HACK-85",
        "category": "event_permission",
        "title": "Hackathon & Event Attendance Policy",
        "rule": "Students with >=85% attendance in all subjects follow Fast Route (Subject Teachers -> TG -> CA -> HOD). Below 85% or >2 hackathons/semester requires TG & CA in-person clearance first. Max 2 hackathons per semester unless HOD overrides.",
    },
    {
        "id": "POL-GRIEV-01",
        "category": "student_grievance",
        "title": "Student Grievance Redressal Policy",
        "rule": "Academic, attendance, lab, or campus grievances are triaged to the student's Teacher Guardian (TG) / Class Advisor (CA) for initial resolution within 48 hours, with escalation to HOD if unresolved.",
    },
    {
        "id": "POL-PURCH-10K",
        "category": "purchase_approval",
        "title": "Departmental Purchase & Reimbursement Policy",
        "rule": "Purchases/reimbursements <= Rs. 10,000 (components, travel, registration) are reviewed by the Technical Coordinator; amounts > Rs. 10,000 require HOD financial sign-off.",
    },
]
PURCHASE_HOD_LIMIT = 10_000

# hours a pending item may wait before the Escalation Agent steps in
SLA_HOURS = {"student_grievance": 48, "purchase_approval": 72, "event_permission": 72}
APPROVAL_NUDGE_HOURS = 72

AGENT_ROSTER = [
    {"name": "Intake Agent", "job": "Cleans the request, detects urgency and missing details."},
    {"name": "Classification Agent", "job": "Scores the text and picks grievance / purchase / event with a confidence."},
    {"name": "Policy Agent", "job": "Retrieves the matching institutional policy and applies its thresholds."},
    {"name": "Eligibility Agent", "job": "Checks attendance and hackathon limits for the requester or every team member."},
    {"name": "Routing Agent", "job": "Chooses the reviewer, honouring leave forwarding and conflicts of interest."},
    {"name": "Notification Agent", "job": "Alerts the reviewer and acknowledges the requester."},
    {"name": "Human Checkpoint Agent", "job": "Records every human approve / reject / meet-in-person decision."},
    {"name": "Policy Exception Agent", "job": "Handles HOD overrides for members blocked by attendance or hackathon limits."},
    {"name": "Escalation Agent", "job": "Sweeps for overdue items, escalates to HOD and nudges slow approvers."},
]


# --------------------------------------------------------------------------- plumbing
@dataclass
class Step:
    agent: str
    action: str
    detail: str = ""
    confidence: Optional[float] = None
    ms: int = 0
    status: str = "ok"       # ok | warn | halt


@dataclass
class Context:
    db: Session
    actor: Optional[User]
    title: str = ""
    description: str = ""
    amount: Optional[float] = None
    hint: Optional[str] = None
    category: str = ""
    confidence: float = 0.0
    urgent: bool = False
    policy_text: str = ""
    assignee: Optional[User] = None
    request: Optional[InstitutionalRequest] = None
    steps: List[Step] = field(default_factory=list)
    halted: bool = False


def _hod(db: Session) -> Optional[User]:
    return db.query(User).filter(User.role == "hod").first()


def _coordinator(db: Session) -> Optional[User]:
    return db.query(User).filter(User.role == "coordinator").first()


def effective_user(db: Session, user: Optional[User]) -> Optional[User]:
    """Leave-aware: a teacher on leave hands over to the substitute, else the HOD."""
    if user and user.on_leave:
        if user.substitute_id:
            return db.get(User, user.substitute_id) or user
        hod = _hod(db)
        if hod and hod.id != user.id:
            return hod
    return user


def log_step(db: Session, actor: Optional[User], step: Step, entity_type: str, entity_id: Optional[int]):
    conf = f" [{round(step.confidence * 100)}% confident]" if step.confidence is not None else ""
    db.add(AuditLog(
        actor_id=actor.id if actor else None,
        actor_name=actor.name if actor else "System",
        agent_name=step.agent,
        action=step.action,
        entity_type=entity_type,
        entity_id=entity_id,
        details=(step.detail + conf).strip(),
    ))


def step_dict(s: Step) -> dict:
    return {"agent": s.agent, "action": s.action, "detail": s.detail,
            "confidence": s.confidence, "ms": s.ms, "status": s.status}


# --------------------------------------------------------------------------- agents
class Agent:
    name = "Agent"

    def run(self, ctx: Context) -> Step:   # pragma: no cover - interface
        raise NotImplementedError


class IntakeAgent(Agent):
    name = "Intake Agent"
    URGENT = re.compile(r"\b(urgent|asap|immediately|emergency|deadline|today|tomorrow)\b", re.I)

    def run(self, ctx: Context) -> Step:
        ctx.title = re.sub(r"\s+", " ", ctx.title).strip()
        ctx.description = re.sub(r"[ \t]+", " ", ctx.description).strip()
        ctx.urgent = bool(self.URGENT.search(f"{ctx.title} {ctx.description}"))
        notes = []
        if len(ctx.description) < 25:
            notes.append("description is very short")
        if ctx.urgent:
            notes.append("urgency keywords found")
        status = "warn" if notes else "ok"
        return Step(self.name, "Normalised request",
                    "; ".join(notes) if notes else "Request text is complete", status=status)


class ClassificationAgent(Agent):
    name = "Classification Agent"
    KEYWORDS = {
        "purchase_approval": {
            r"\b(purchase|buy|bought|reimburse\w*|budget|invoice|bill|quotation|vendor)\b": 2,
            r"\b(hardware|component|sensor|raspberry|arduino|laptop|licen[cs]e|subscription)\b": 1.5,
            r"\b(rs\.?|inr|rupees?|cost|price|amount|₹)\b": 1,
        },
        "student_grievance": {
            r"\b(grievance|complaint|harass\w*|unfair|bias|ragging|bully\w*)\b": 3,
            r"\b(marks|attendance|internals?|lab|wifi|wi-fi|hostel|canteen|bus|library|faculty|teacher)\b": 1.2,
            r"\b(issue|problem|delay|not working|broken|connectivity|not able|unable)\b": 1,
        },
        "event_permission": {
            r"\b(hackathon|event|fest|competition|contest|workshop|seminar|conference|symposium)\b": 2,
            r"\b(permission|participate|participation|attend|team|leave letter|on[- ]duty|od)\b": 1.5,
        },
    }

    def run(self, ctx: Context) -> Step:
        if ctx.hint in self.KEYWORDS:
            ctx.category, ctx.confidence = ctx.hint, 1.0
            return Step(self.name, f"Category set to {ctx.category}",
                        "Requester chose the category manually", confidence=1.0)

        text = f"{ctx.title} {ctx.description}".lower()
        scores, hits = {}, {}
        for cat, patterns in self.KEYWORDS.items():
            total, found = 0.0, []
            for pat, weight in patterns.items():
                m = re.findall(pat, text, re.I)
                if m:
                    total += weight * min(len(m), 2)
                    found.append(m[0] if isinstance(m[0], str) else m[0][0])
            scores[cat], hits[cat] = total, found
        if ctx.amount and ctx.amount > 0:
            scores["purchase_approval"] += 4
            hits["purchase_approval"].append(f"amount Rs.{ctx.amount:g}")

        best = max(scores, key=scores.get)
        total = sum(scores.values())
        if scores[best] == 0:
            ctx.category, ctx.confidence = "event_permission", 0.35
            return Step(self.name, "Defaulted to event_permission",
                        "No strong keywords found; defaulting to the event desk", confidence=0.35, status="warn")
        ctx.category = best
        ctx.confidence = round(min(0.99, scores[best] / total * 0.85 + 0.15), 2)
        status = "ok" if ctx.confidence >= 0.6 else "warn"
        return Step(self.name, f"Classified as {best}",
                    "Matched: " + ", ".join(hits[best][:5]), confidence=ctx.confidence, status=status)


class PolicyAgent(Agent):
    name = "Policy Agent"

    def run(self, ctx: Context) -> Step:
        pol = next((p for p in POLICIES if p["category"] == ctx.category), POLICIES[0])
        ctx.policy_text = f"[{pol['id']}] {pol['title']}: {pol['rule']}"
        extra = ""
        if ctx.category == "purchase_approval":
            amt = ctx.amount or 0
            extra = (f"Rs.{amt:g} exceeds Rs.{PURCHASE_HOD_LIMIT:,}: HOD sign-off required"
                     if amt > PURCHASE_HOD_LIMIT else
                     f"Rs.{amt:g} is within Rs.{PURCHASE_HOD_LIMIT:,}: Technical Coordinator can approve")
        elif ctx.category == "student_grievance":
            extra = f"Must be resolved in {SLA_HOURS['student_grievance']}h or it escalates to HOD"
        return Step(self.name, f"Retrieved {pol['id']}", extra or pol["title"])


class EligibilityAgent(Agent):
    """For event requests: advisory check of the requester's attendance and hackathon count."""
    name = "Eligibility Agent"

    def run(self, ctx: Context) -> Step:
        u = ctx.actor
        if ctx.category != "event_permission" or not u or u.role != "student" or not u.usn:
            return Step(self.name, "Skipped", "Eligibility only applies to student event requests")
        rows = ctx.db.query(Attendance).filter(Attendance.usn == u.usn).all()
        if not rows:
            return Step(self.name, "No attendance on file", "Reviewer will verify manually", status="warn")
        low = [r for r in rows if r.percent < ATTENDANCE_MIN]
        if low:
            return Step(self.name, "Attendance below threshold",
                        f"{len(low)} subject(s) under {ATTENDANCE_MIN:g}%; reviewer will see this flag", status="warn")
        return Step(self.name, "Attendance clear", f"All {len(rows)} subjects at {ATTENDANCE_MIN:g}% or above")


class RoutingAgent(Agent):
    name = "Routing Agent"

    def run(self, ctx: Context) -> Step:
        db, u = ctx.db, ctx.actor
        hod, coord = _hod(db), _coordinator(db)
        reason = ""
        if ctx.category == "purchase_approval":
            if (ctx.amount or 0) > PURCHASE_HOD_LIMIT:
                target, reason = hod, "amount above Rs.10,000"
            else:
                target, reason = coord or hod, "amount within coordinator limit"
        elif ctx.category == "student_grievance":
            target, reason = None, "TG first, then CA, then HOD"
            if u and u.tg_id:
                target = db.get(User, u.tg_id)
            elif u and u.ca_id:
                target = db.get(User, u.ca_id)
            target = target or hod
        else:
            target, reason = coord or hod, "event desk"

        # no self-review: if the requester would review their own request, go to HOD
        if target and u and target.id == u.id:
            target, reason = hod, "avoided self-review"
        final = effective_user(db, target)
        if final and target and final.id != target.id:
            reason += f"; {target.name} is on leave, forwarded to {final.name}"
        ctx.assignee = final
        if not final:
            ctx.halted = True
            return Step(self.name, "No reviewer found", "No HOD configured", status="halt")
        return Step(self.name, f"Assigned to {final.name}", f"{final.role.upper()} - {reason}")


class NotificationAgent(Agent):
    name = "Notification Agent"

    def run(self, ctx: Context) -> Step:
        if not ctx.assignee or not ctx.request:
            return Step(self.name, "Skipped", "Nothing to notify", status="warn")
        prefix = "URGENT " if ctx.urgent else ""
        notify(ctx.db, ctx.assignee.id,
               f"{prefix}New {ctx.category.replace('_', ' ')} assigned to you: {ctx.request.title}")
        if ctx.actor:
            notify(ctx.db, ctx.actor.id,
                   f"Your request '{ctx.request.title}' was routed to {ctx.assignee.name}.")
        return Step(self.name, "Reviewer and requester notified", f"{ctx.assignee.name} + requester")


# --------------------------------------------------------------------------- orchestrator
class Orchestrator:
    """Runs the pipeline for a new institutional request."""

    def __init__(self):
        self.pre: List[Agent] = [IntakeAgent(), ClassificationAgent(), PolicyAgent(),
                                 EligibilityAgent(), RoutingAgent()]
        self.post: List[Agent] = [NotificationAgent()]

    def _run(self, agent: Agent, ctx: Context):
        t0 = time.perf_counter()
        step = agent.run(ctx)
        step.ms = max(1, int((time.perf_counter() - t0) * 1000))
        ctx.steps.append(step)
        return step

    def handle_request(self, db: Session, actor: User, title: str, description: str,
                       amount: Optional[float], hint: Optional[str]) -> Context:
        ctx = Context(db=db, actor=actor, title=title, description=description,
                      amount=amount, hint=hint)
        for agent in self.pre:
            if self._run(agent, ctx).status == "halt":
                break
        if ctx.halted:
            return ctx

        ctx.request = InstitutionalRequest(
            requester_id=actor.id, category=ctx.category, title=ctx.title,
            description=ctx.description, amount=amount, policy_matched=ctx.policy_text,
            assigned_to_id=ctx.assignee.id, status="pending")
        db.add(ctx.request)
        db.flush()

        for agent in self.post:
            self._run(agent, ctx)
        for s in ctx.steps:
            log_step(db, actor, s, "request", ctx.request.id)
        return ctx


orchestrator = Orchestrator()


# --------------------------------------------------------------------------- team workflow trace
def trace_team_submission(db: Session, actor: User, team: Team, route_stages: List[str]) -> List[Step]:
    """Called right after wf.submit_team: turns the engine result into an agent trace."""
    members = db.query(TeamMember).filter(TeamMember.team_id == team.id).all()
    active = [m for m in members if m.status == "accepted"]
    blocked = [m for m in members if m.status == "rejected"]
    flagged = [m for m in active if m.flag == "needs_meeting"]
    steps = [
        Step("Eligibility Agent", f"Checked {len(members)} member(s)",
             f"{len(active) - len(flagged)} clear, {len(flagged)} need a meeting, {len(blocked)} blocked "
             f"(min {ATTENDANCE_MIN:g}% attendance, max {MAX_HACKATHONS_PER_SEM} hackathons/sem)",
             status="warn" if flagged or blocked else "ok"),
    ]
    if team.route:
        steps.append(Step("Routing Agent", f"{team.route.title()} route selected",
                          " -> ".join(s.upper() for s in route_stages)))
    steps.append(Step("Notification Agent", "Approvers and team alerted",
                      f"First stage: {route_stages[team.stage_index].upper()}" if team.status == "in_review"
                      else f"Team status: {team.status}"))
    for s in steps:
        log_step(db, actor, s, "team", team.id)
    return steps


# --------------------------------------------------------------------------- escalation agent
def run_escalation_sweep(db: Session, now: Optional[datetime] = None, log_idle: bool = True) -> List[Step]:
    """Finds overdue items. Safe to run repeatedly: escalated requests move to HOD once,
    and approver nudges are de-duplicated per 24h."""
    now = now or datetime.utcnow()
    hod = _hod(db)
    steps: List[Step] = []
    if not hod:
        return steps
    agent = "Escalation Agent"

    # 1. overdue institutional requests -> HOD
    pending = db.query(InstitutionalRequest).filter(
        InstitutionalRequest.status.in_(["pending", "meet_in_person"])).all()
    for r in pending:
        limit = timedelta(hours=SLA_HOURS.get(r.category, 72))
        if now - r.created_at < limit or r.assigned_to_id == hod.id:
            continue
        old = db.get(User, r.assigned_to_id)
        r.assigned_to_id = hod.id
        notify(db, hod.id, f"Escalated: '{r.title}' was pending with {old.name if old else 'reviewer'} beyond the "
                           f"{SLA_HOURS.get(r.category, 72)}h SLA")
        notify(db, r.requester_id, f"Your request '{r.title}' was escalated to the HOD because it was overdue.")
        if old:
            notify(db, old.id, f"'{r.title}' was escalated to the HOD (SLA exceeded).")
        s = Step(agent, f"Escalated request #{r.id} to HOD",
                 f"'{r.title}' overdue; was with {old.name if old else 'unknown'}", status="warn")
        log_step(db, None, s, "request", r.id)
        steps.append(s)

    # 2. slow hackathon approvals -> gentle nudge (once per 24h)
    cutoff = now - timedelta(hours=APPROVAL_NUDGE_HOURS)
    for a in db.query(Approval).filter(Approval.status == "pending").all():
        team = db.get(Team, a.team_id)
        if not team or team.status != "in_review" or team.created_at > cutoff:
            continue
        recent = db.query(AuditLog).filter(
            AuditLog.agent_name == agent, AuditLog.entity_type == "approval",
            AuditLog.entity_id == a.id, AuditLog.created_at > now - timedelta(hours=24)).first()
        if recent:
            continue
        notify(db, a.assignee_id, f"Reminder: {a.stage.upper()} approval for team '{team.name}' is still pending")
        s = Step(agent, f"Nudged {a.stage.upper()} approver", f"Team '{team.name}' waiting on approval #{a.id}")
        log_step(db, None, s, "approval", a.id)
        steps.append(s)

    if not steps and log_idle:
        s = Step(agent, "Sweep complete", "Nothing overdue")
        log_step(db, None, s, "system", None)
        steps.append(s)
    return steps
