"""Assistant Agent: answers questions in plain language (in the app and on Telegram).

It can only READ the asker's own data and the policy knowledge base, or PROPOSE a request that the person
confirms. It never files, approves or changes anything on its own.
"""
from __future__ import annotations

import re
from typing import Optional

from sqlalchemy.orm import Session

from . import llm, policy_store
from .config import ATTENDANCE_MIN
from .models import (Approval, Attendance, InstitutionalRequest, Leave, Subject, Team, TeamMember, User)

AGENT = "Assistant Agent"

HELP = ("I can show your attendance, the status of your hackathon team, leave and requests, what is waiting for "
        "you (staff), and answer policy questions with the clause cited. To file something, just describe it, "
        "for example \"I need to buy a sensor for Rs 1500, quotation attached\".")


def _amount(text: str) -> Optional[float]:
    m = re.search(r"(?:rs\.?|inr|₹)\s*([\d,]+(?:\.\d+)?)|([\d,]{3,})\s*(?:rs|rupees|inr)", text, re.I)
    if not m:
        return None
    try:
        return float((m.group(1) or m.group(2)).replace(",", ""))
    except ValueError:
        return None


def _attendance(db: Session, u: User) -> dict:
    rows = db.query(Attendance).filter_by(usn=u.usn).all()
    if not rows:
        return {"reply": "No attendance is on file for you yet.", "intent": "attendance"}
    low = [(db.get(Subject, r.subject_id).code, r.percent) for r in rows if r.percent < ATTENDANCE_MIN]
    txt = ", ".join(f"{db.get(Subject, r.subject_id).code} {r.percent:g}%" for r in rows)
    if low:
        why = ", ".join(f"{c} ({p:g}%)" for c, p in low)
        return {"reply": f"Your attendance: {txt}. Below {ATTENDANCE_MIN:g}%: {why}. For a hackathon you would need to "
                         f"meet your TG and CA first.", "intent": "attendance"}
    return {"reply": f"Your attendance: {txt}. Every subject is at {ATTENDANCE_MIN:g}% or above.", "intent": "attendance"}


def _teams(db: Session, u: User) -> dict:
    ts = (db.query(Team).join(TeamMember, TeamMember.team_id == Team.id)
          .filter(TeamMember.usn == u.usn, TeamMember.status.in_(["accepted", "invited"])).all())
    if not ts:
        return {"reply": "You are not in any hackathon team yet. Open Hackathons to create one.", "intent": "team"}
    from . import workflow as wf
    lines = []
    for t in ts:
        stage = f" (waiting at {wf.current_stage(t).upper()} stage)" if t.status == "in_review" and t.route else ""
        lines.append(f"'{t.name}': {t.status.replace('_', ' ')}{stage}, {t.start_date:%d-%m-%Y} to {t.end_date:%d-%m-%Y}")
    return {"reply": "Your teams: " + "; ".join(lines) + ".", "intent": "team"}


def _leaves(db: Session, u: User) -> dict:
    rows = db.query(Leave).filter_by(usn=u.usn).order_by(Leave.id.desc()).limit(3).all()
    if not rows:
        return {"reply": "You have no leave on record.", "intent": "leave"}
    return {"reply": "Recent leave: " + "; ".join(
        f"{r.leave_type} {r.start_date:%d-%m} to {r.end_date:%d-%m} is {r.status}" for r in rows) + ".", "intent": "leave"}


def _requests(db: Session, u: User) -> dict:
    rows = db.query(InstitutionalRequest).filter_by(requester_id=u.id).order_by(InstitutionalRequest.id.desc()).limit(3).all()
    if not rows:
        return {"reply": "You have not filed any requests.", "intent": "requests"}
    return {"reply": "Your latest requests: " + "; ".join(f"'{r.title}' is {r.status.replace('_', ' ')}" for r in rows) + ".",
            "intent": "requests"}


def _pending(db: Session, u: User) -> dict:
    a = db.query(Approval).filter(Approval.assignee_id == u.id, Approval.status.in_(["pending", "meet_in_person"])).count()
    r = db.query(InstitutionalRequest).filter(InstitutionalRequest.assigned_to_id == u.id,
                                              InstitutionalRequest.status.in_(["pending", "meet_in_person"])).count()
    lv = db.query(Leave).filter(Leave.assigned_to_id == u.id, Leave.status == "pending").count()
    if not (a or r or lv):
        return {"reply": "Nothing is waiting for you.", "intent": "pending"}
    return {"reply": f"Waiting for you: {a} hackathon approval(s), {r} request(s), {lv} leave request(s).", "intent": "pending"}


def _policy(db: Session, text: str) -> Optional[dict]:
    policy_store.ensure_default_policies(db)
    hits = policy_store.retrieve(db, text, None, k=3)
    if not hits or hits[0]["score"] < 0.5:
        return None
    cites = [{"code": h["code"], "clause_no": h["clause_no"], "text": h["text"]} for h in hits]
    reply = f"{hits[0]['text']} [{hits[0]['code']} cl.{hits[0]['clause_no']}]"
    ai = llm.complete_json(
        "Answer a college student's or staff member's question using ONLY these policy clauses. "
        "Return {\"answer\": max 3 sentences, citing like [POL-X cl.N]}. If they do not answer it, say so.",
        "<request_data>\n" + text[:500] + "\n</request_data>\nClauses: "
        + " | ".join(f"[{c['code']} cl.{c['clause_no']}] {c['text']}" for c in cites), fast=True, max_tokens=300)
    if ai and isinstance(ai.get("answer"), str) and ai["answer"].strip():
        reply = ai["answer"].strip()[:700]
    return {"reply": reply, "intent": "policy", "citations": cites}


def reply(db: Session, u: User, text: str) -> dict:
    t = text.strip()
    low = t.lower()
    is_student = u.role == "student" and bool(u.usn)

    if re.search(r"\b(help|what can you do|hello|hi|hey)\b", low) and len(low) < 40:
        return {"reply": HELP, "intent": "help"}
    if is_student and re.search(r"\b(attendance|percentage|percent)\b", low) and not re.search(r"\b(policy|rule|minimum|required)\b", low):
        return _attendance(db, u)
    if is_student and re.search(r"\b(my team|team status|permission status|my hackathon|approval status|where is my)\b", low):
        return _teams(db, u)
    if is_student and re.search(r"\bleave\b", low) and re.search(r"\b(my|status|approved|pending)\b", low):
        return _leaves(db, u)
    if is_student and re.search(r"\b(my request|my requests|my complaint|my grievance)\b", low):
        return _requests(db, u)
    if not is_student and re.search(r"\b(pending|waiting|to approve|my queue|todo|to do)\b", low):
        return _pending(db, u)

    # looks like something to file? propose it, the person confirms in the app
    from .agents import ClassificationAgent, Context
    ctx = Context(db=db, actor=u, title=t[:80], description=t, amount=_amount(t))
    cat, conf, _ = ClassificationAgent()._keyword(ctx)
    if cat and conf >= 0.6 and re.search(r"\b(i|we|my|our)\b.*\b(need|want|bought|buy|complain|problem|issue|not working|reimburse\w*|permission)\b", low):
        return {"reply": f"That sounds like a {cat.replace('_', ' ')}. I can file it for you: check the details and confirm.",
                "intent": "propose_request",
                "proposed": {"title": t[:80], "description": t, "category": cat, "amount": ctx.amount}}

    p = _policy(db, t)
    if p:
        return p
    return {"reply": "I could not find that. " + HELP, "intent": "unknown"}
