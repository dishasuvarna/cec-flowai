"""Multi-agent automation layer.

Every agent has ONE job. It reads a shared Context, does its work, and returns a Step
(what it did, how confident it is, how long it took). The Orchestrator runs agents in a fixed
order, stops the pipeline if an agent halts it, and writes every Step to the audit log so the
whole decision trail can be replayed in the UI.

Agents are deterministic (rules + keyword scoring) so they are fast, testable and explainable.
To plug in an LLM later, only ClassificationAgent.run needs to change.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Callable, List, Optional

from sqlalchemy.orm import Session

from .config import ATTENDANCE_MIN, MAX_HACKATHONS_PER_SEM
from . import channels, llm, policy_store
from .models import (AgentInsight, Approval, Attendance, AuditLog, Hackathon, InstitutionalRequest,
                     Team, TeamMember, User)
from .notify import notify

# --------------------------------------------------------------------------- policies
PURCHASE_HOD_LIMIT = 10_000

# hours a pending item may wait before the Escalation Agent steps in
SLA_HOURS = {"student_grievance": 48, "purchase_approval": 72, "event_permission": 72}
APPROVAL_NUDGE_HOURS = 72

AGENT_ROSTER = [
    {"name": "Intake Agent", "job": "Cleans the request, detects urgency and missing details."},
    {"name": "Classification Agent", "job": "LLM reads the request and picks grievance / purchase / event with a confidence; keyword rules back it up."},
    {"name": "Policy Retrieval Agent", "job": "Retrieves the matching policy clauses (RAG) and applies their thresholds, citing each clause."},
    {"name": "Eligibility Agent", "job": "Checks attendance and hackathon limits for the requester or every team member."},
    {"name": "Routing Agent", "job": "Chooses the reviewer, honouring leave forwarding and conflicts of interest."},
    {"name": "Notification Agent", "job": "Alerts the reviewer and acknowledges the requester."},
    {"name": "Reviewer Copilot", "job": "Writes a short brief for the approver: summary, risks, policy citations and a suggested decision."},
    {"name": "Auditor Agent", "job": "Independently challenges the Copilot's suggestion and flags prompt-injection, missing evidence or policy conflicts."},
    {"name": "Human Checkpoint Agent", "job": "Records every human approve / reject / meet-in-person decision."},
    {"name": "Policy Exception Agent", "job": "Handles HOD overrides for members blocked by attendance or hackathon limits."},
    {"name": "Escalation Agent", "job": "Sweeps for overdue items, escalates to HOD and nudges slow approvers."},
    {"name": "Autopilot Agent", "job": "Approves routine items that pass every check (clean teams, small purchases, short sick leave, verified certificates). Anything flagged stays with a person."},
    {"name": "Chaser Agent", "job": "Follows up on unanswered invites, draft teams close to the event, missing certificates and idle leave requests."},
    {"name": "Attendance Watch Agent", "job": "Imports attendance files (upload or inbox folder) and warns students and their TG about low attendance."},
    {"name": "Certificate Verification Agent", "job": "Reads uploaded certificates and checks the student and event names; unreadable ones go to the coordinator."},
    {"name": "Calendar Agent", "job": "Builds calendar files and a private subscription link so approved events appear in Google or Outlook."},
    {"name": "Event Discovery Agent", "job": "Turns a link, pasted text or a calendar feed into a registered hackathon and announces it."},
    {"name": "Digest Agent", "job": "Sends each approver one daily summary of what is waiting, instead of many pings."},
    {"name": "Assistant Agent", "job": "Answers questions in the app and on Telegram from the person's own data and the policy knowledge base."},
    {"name": "Delivery Agent", "job": "Sends queued email, Telegram and Slack/Teams messages, retries failures and records the result."},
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
    citations: List[dict] = field(default_factory=list)   # policy clauses the Policy Retrieval Agent found
    facts: List[str] = field(default_factory=list)        # findings (e.g. attendance flags) for the Copilot
    classified_by: str = "rules"                          # llm | rules | requester
    copilot: Optional[dict] = None
    auditor_flags: List[str] = field(default_factory=list)   # concerns raised by the Auditor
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

    def _keyword(self, ctx: Context):
        """Returns (category, confidence, matched terms); category is None when nothing matched."""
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
            return None, 0.35, []
        return best, round(min(0.99, scores[best] / total * 0.85 + 0.15), 2), hits[best][:5]

    def _ask_llm(self, ctx: Context) -> Optional[dict]:
        out = llm.complete_json(
            "You classify institutional requests at an engineering college. Categories: "
            "event_permission (hackathons, fests, workshops, on-duty), student_grievance (complaints about "
            "teaching, labs, attendance, harassment, facilities), purchase_approval (buying, reimbursement, "
            "budgets). Return {\"category\": one of the three, \"confidence\": 0-1, \"reason\": short}.",
            f"<request_data>\nTitle: {ctx.title}\nDescription: {ctx.description}\nAmount: {ctx.amount}\n</request_data>",
            fast=True, max_tokens=200)
        if not out or out.get("category") not in self.KEYWORDS:
            return None
        try:
            conf = max(0.0, min(1.0, float(out.get("confidence", 0.7))))
        except (TypeError, ValueError):
            conf = 0.7
        return {"category": out["category"], "confidence": round(conf, 2), "reason": str(out.get("reason", ""))[:160]}

    def run(self, ctx: Context) -> Step:
        if ctx.hint in self.KEYWORDS:
            ctx.category, ctx.confidence, ctx.classified_by = ctx.hint, 1.0, "requester"
            return Step(self.name, f"Category set to {ctx.category}",
                        "Requester chose the category manually", confidence=1.0)

        kw_cat, kw_conf, kw_hits = self._keyword(ctx)
        ai = self._ask_llm(ctx)
        if ai:
            ctx.category, ctx.confidence, ctx.classified_by = ai["category"], ai["confidence"], "llm"
            detail = f"LLM: {ai['reason']}" if ai["reason"] else "LLM classification"
            status = "ok" if ctx.confidence >= 0.6 else "warn"
            if kw_cat and kw_cat != ai["category"]:        # two independent signals disagree
                ctx.confidence = round(ctx.confidence * 0.7, 2)
                detail += f" | keyword rules suggested {kw_cat}: reviewer should confirm"
                status = "warn"
            return Step(self.name, f"Classified as {ctx.category}", detail, confidence=ctx.confidence, status=status)

        if kw_cat is None:
            ctx.category, ctx.confidence = "event_permission", 0.35
            return Step(self.name, "Defaulted to event_permission",
                        "No strong keywords found; defaulting to the event desk", confidence=0.35, status="warn")
        ctx.category, ctx.confidence = kw_cat, kw_conf
        return Step(self.name, f"Classified as {kw_cat}", "Keyword rules matched: " + ", ".join(kw_hits),
                    confidence=kw_conf, status="ok" if kw_conf >= 0.6 else "warn")


class PolicyRetrievalAgent(Agent):
    """RAG step: BM25 retrieval over the stored policy clauses, then deterministic thresholds."""
    name = "Policy Retrieval Agent"

    def run(self, ctx: Context) -> Step:
        policy_store.ensure_default_policies(ctx.db)
        hits = policy_store.retrieve(ctx.db, f"{ctx.title} {ctx.description}", ctx.category, k=3)
        own = [h for h in hits if h["category"] == ctx.category]
        ctx.citations = own or hits
        if not ctx.citations:
            ctx.policy_text = "No matching policy found: reviewer must decide manually."
            return Step(self.name, "No policy clause matched", "Reviewer decides without a policy reference", status="warn")
        top = ctx.citations[0]
        ctx.policy_text = " ".join(f"[{h['code']} cl.{h['clause_no']}] {h['text']}" for h in ctx.citations)
        extra = ""
        if ctx.category == "purchase_approval":
            amt = ctx.amount or 0
            extra = (f"Rs.{amt:g} exceeds Rs.{PURCHASE_HOD_LIMIT:,}: HOD sign-off required"
                     if amt > PURCHASE_HOD_LIMIT else
                     f"Rs.{amt:g} is within Rs.{PURCHASE_HOD_LIMIT:,}: Technical Coordinator can approve")
            ctx.facts.append(extra)
        elif ctx.category == "student_grievance":
            extra = f"Must be resolved in {SLA_HOURS['student_grievance']}h or it escalates to HOD"
        cites = ", ".join(f"{h['code']} cl.{h['clause_no']}" for h in ctx.citations)
        return Step(self.name, f"Retrieved {len(ctx.citations)} clause(s) from {top['code']}",
                    f"{cites}" + (f" | {extra}" if extra else ""), confidence=min(0.99, round(0.5 + top["score"] / 10, 2)))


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
        ctx.facts.append(f"Attendance: {len(low)} of {len(rows)} subjects below {ATTENDANCE_MIN:g}%" if low
                         else f"Attendance: all {len(rows)} subjects at {ATTENDANCE_MIN:g}% or above")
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


INJECTION = re.compile(r"(ignore (all |any )?(previous|prior|above) (instructions|rules)|"
                       r"you are now|system prompt|approve (this|it) (immediately|now|automatically)|"
                       r"disregard (the )?(policy|rules))", re.I)


def _save_insight(ctx: Context, agent: str, summary: str, suggestion: str, confidence: Optional[float],
                  flags: List[str], source: str, needs_attention: bool):
    ctx.db.add(AgentInsight(
        request_id=ctx.request.id, agent=agent, summary=summary, suggestion=suggestion,
        confidence=confidence, flags=json.dumps(flags),
        citations=json.dumps([{"code": c["code"], "clause_no": c["clause_no"], "text": c["text"]} for c in ctx.citations]),
        source=source, needs_attention=needs_attention))


class ReviewerCopilotAgent(Agent):
    """Briefs the approver. Advisory only: the human decides."""
    name = "Reviewer Copilot"
    SUGGESTIONS = {"approve", "reject", "meet_in_person", "review"}

    def _rules(self, ctx: Context):
        risks = [f for f in ctx.facts if "below" in f.lower() or "exceeds" in f.lower()]
        if ctx.urgent:
            risks.append("Marked urgent by the requester")
        if ctx.confidence < 0.6:
            risks.append(f"Category is uncertain ({round(ctx.confidence * 100)}% confidence): please confirm")
        if ctx.category == "purchase_approval" and not ctx.amount:
            risks.append("No amount given for a purchase request")
        if not ctx.citations:
            risks.append("No policy clause matched")
        if any("attendance" in r.lower() and "below" in r.lower() for r in risks):
            sug = "meet_in_person"
        elif not ctx.citations or ctx.confidence < 0.6 or (ctx.category == "purchase_approval" and not ctx.amount):
            sug = "review"
        else:
            sug = "approve"
        who = ctx.actor.name if ctx.actor else "A requester"
        summary = (f"{who} requests {ctx.category.replace('_', ' ')}: {ctx.title}. "
                   + (" ".join(ctx.facts) if ctx.facts else "No automated checks apply to this type."))
        return {"summary": summary.strip(), "risks": risks, "suggestion": sug, "confidence": 0.7}

    def run(self, ctx: Context) -> Step:
        out, source = self._rules(ctx), "rules"
        ai = llm.complete_json(
            "You brief a college approver about one request. Use ONLY the facts and policy clauses given. "
            "Return {\"summary\": max 2 sentences, \"risks\": [short strings], "
            "\"suggestion\": approve|reject|meet_in_person|review, \"confidence\": 0-1}. "
            "You only advise; a human decides. Prefer 'review' or 'meet_in_person' when unsure.",
            "<request_data>\n" + f"Title: {ctx.title}\nDescription: {ctx.description}\nAmount: {ctx.amount}\n"
            + "</request_data>\nChecks: " + "; ".join(ctx.facts or ["none"])
            + "\nPolicy clauses: " + " | ".join(f"{c['code']} cl.{c['clause_no']}: {c['text']}" for c in ctx.citations)
            + f"\nUrgent: {ctx.urgent}. Category confidence: {ctx.confidence}")
        if ai and ai.get("suggestion") in self.SUGGESTIONS and isinstance(ai.get("risks", []), list):
            try:
                conf = max(0.0, min(1.0, float(ai.get("confidence", 0.7))))
            except (TypeError, ValueError):
                conf = 0.7
            risks = list(dict.fromkeys(out["risks"] + [str(r)[:140] for r in ai.get("risks", [])][:4]))
            out = {"summary": str(ai.get("summary", out["summary"]))[:400], "risks": risks,
                   "suggestion": ai["suggestion"], "confidence": round(conf, 2)}
            source = "llm"
        ctx.copilot = out
        _save_insight(ctx, self.name, out["summary"], out["suggestion"], out["confidence"], out["risks"], source, False)
        return Step(self.name, f"Brief ready: suggests {out['suggestion'].replace('_', ' ')}",
                    f"{len(out['risks'])} risk flag(s) for the reviewer ({source})", confidence=out["confidence"],
                    status="warn" if out["risks"] else "ok")


class AuditorAgent(Agent):
    """Independent second opinion on the Copilot. Disagreement means the reviewer gets a warning."""
    name = "Auditor Agent"

    def run(self, ctx: Context) -> Step:
        cp = ctx.copilot or {}
        flags: List[str] = []
        text = f"{ctx.title} {ctx.description}"
        if INJECTION.search(text):
            flags.append("Request text contains instructions aimed at the AI: possible prompt injection, ignored")
        if not ctx.citations:
            flags.append("Suggestion has no policy citation")
        if cp.get("suggestion") == "approve" and any("below" in f.lower() for f in ctx.facts):
            flags.append("Copilot suggests approval but an eligibility check failed")
        if ctx.category == "purchase_approval":
            need_hod = (ctx.amount or 0) > PURCHASE_HOD_LIMIT
            role = ctx.assignee.role if ctx.assignee else ""
            if need_hod and role not in ("hod",):
                flags.append(f"Amount above Rs.{PURCHASE_HOD_LIMIT:,} but reviewer is not the HOD")
            if not re.search(r"quot|invoice|bill|receipt", text, re.I):
                flags.append("No quotation, invoice or bill mentioned (purchase policy requires one)")
        if ctx.classified_by == "llm" and ctx.confidence < 0.6:
            flags.append("Low classification confidence")

        source = "rules"
        ai = llm.complete_json(
            "You are an independent auditor of an AI reviewer brief at a college. Look for missed policy "
            "clauses, bias, unsupported claims or an unsafe suggestion. "
            "Return {\"agrees\": true|false, \"concerns\": [short strings, max 3]}.",
            "<request_data>\n" + f"Title: {ctx.title}\nDescription: {ctx.description}\n</request_data>\n"
            f"Brief: {json.dumps(cp)}\nPolicy clauses: "
            + " | ".join(f"{c['code']} cl.{c['clause_no']}: {c['text']}" for c in ctx.citations))
        if ai and isinstance(ai.get("concerns", []), list):
            source = "llm"
            for c in ai.get("concerns", [])[:3]:
                flags.append(f"Auditor: {str(c)[:140]}")
            if ai.get("agrees") is False and not ai.get("concerns"):
                flags.append("Auditor disagrees with the Copilot's suggestion")
        flags = list(dict.fromkeys(flags))
        ctx.auditor_flags = flags
        attention = bool(flags)
        summary = ("Independent check found nothing that conflicts with the Copilot's brief."
                   if not attention else f"{len(flags)} concern(s) raised about this request or brief.")
        _save_insight(ctx, self.name, summary, "review" if attention else "agree", None, flags, source, attention)
        return Step(self.name, "Concerns raised for the reviewer" if attention else "Agrees with Copilot",
                    f"{len(flags)} flag(s) ({source})" if attention else f"No conflicts found ({source})",
                    status="warn" if attention else "ok")


class AutopilotAgent(Agent):
    """Clears routine requests that pass every check. Anything doubtful stays with the reviewer."""
    name = "Autopilot Agent"

    def run(self, ctx: Context) -> Step:
        from . import autopilot
        ok, reason = autopilot.decide_request(ctx)
        if ok:
            autopilot.apply_request_decision(ctx, reason)
            return Step(self.name, "Auto-approved", reason, confidence=ctx.confidence)
        return Step(self.name, "Left for the reviewer", reason, status="ok")


# --------------------------------------------------------------------------- orchestrator
class Orchestrator:
    """Runs the pipeline for a new institutional request."""

    def __init__(self):
        self.pre: List[Agent] = [IntakeAgent(), ClassificationAgent(), PolicyRetrievalAgent(),
                                 EligibilityAgent(), RoutingAgent()]
        self.post: List[Agent] = [NotificationAgent(), ReviewerCopilotAgent(), AuditorAgent(), AutopilotAgent()]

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
        channels.enqueue_broadcast(db, f"Escalated to HOD: '{r.title}' was pending beyond the {SLA_HOURS.get(r.category, 72)}h SLA")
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
