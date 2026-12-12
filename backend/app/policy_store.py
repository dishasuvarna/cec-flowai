"""Policy knowledge base + retrieval (the RAG layer behind the Policy Retrieval Agent).

Policies are stored as clauses. Retrieval is BM25 (pure Python, no extra dependency, deterministic and
explainable). HODs add or replace policies by uploading text/PDF; a new upload of the same policy code
becomes the next version and the old clauses are deactivated (kept for the audit history).
"""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import List, Optional

from sqlalchemy.orm import Session

from .models import PolicyClause

DEFAULT_POLICIES = [
    {"code": "POL-HACK-85", "category": "event_permission", "title": "Hackathon & Event Attendance Policy",
     "clauses": [
         "Students with 85% or more attendance in every subject follow the Fast Route: Subject Teachers, then TG, then CA, then HOD.",
         "A student below 85% in any subject, or with more than 2 hackathons in the semester, must meet the TG and CA in person before approval (Slow Route).",
         "A maximum of 2 hackathons per semester is allowed unless the HOD grants an override.",
         "A student cannot be in two teams whose event dates overlap."]},
    {"code": "POL-GRIEV-01", "category": "student_grievance", "title": "Student Grievance Redressal Policy",
     "clauses": [
         "Academic, attendance, lab or campus grievances go first to the student's Teacher Guardian (TG), or the Class Advisor (CA) if no TG is assigned.",
         "A grievance must be resolved within 48 hours; unresolved grievances escalate to the HOD.",
         "Grievances about harassment, ragging or bias are handled by the HOD directly and are never reviewed by the person complained about."]},
    {"code": "POL-PURCH-10K", "category": "purchase_approval", "title": "Departmental Purchase & Reimbursement Policy",
     "clauses": [
         "Purchases and reimbursements up to Rs. 10,000 (components, travel, registration) are reviewed by the Technical Coordinator.",
         "Purchases above Rs. 10,000 require HOD financial sign-off.",
         "A quotation or invoice must accompany every purchase or reimbursement request.",
         "Reimbursement claims must be submitted within 30 days of the expense."]},
]

_STOP = set("a an the of to in on for and or is are be by with at as it this that from your you we i my our".split())


def tokenize(text: str) -> List[str]:
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOP and len(w) > 1]


def ensure_default_policies(db: Session) -> None:
    if db.query(PolicyClause).count():
        return
    for p in DEFAULT_POLICIES:
        for i, t in enumerate(p["clauses"], 1):
            db.add(PolicyClause(policy_code=p["code"], title=p["title"], category=p["category"],
                                clause_no=i, text=t, source="built-in"))
    db.flush()


def split_clauses(text: str, max_len: int = 600) -> List[str]:
    """Split a policy document into clauses: numbered lines first, else paragraphs."""
    text = text.replace("\r", "")
    parts = re.split(r"\n\s*(?=(?:\d+[\.\)]|[a-z]\)|clause\s+\d+)\s)", text, flags=re.I)
    if len(parts) < 2:
        parts = [p for p in re.split(r"\n\s*\n", text)]
    out = []
    for p in parts:
        p = re.sub(r"\s+", " ", p).strip()
        while len(p) > max_len:                       # long clause: cut at a sentence boundary
            cut = p.rfind(". ", 0, max_len) + 1 or max_len
            out.append(p[:cut].strip())
            p = p[cut:].strip()
        if len(p) >= 12:
            out.append(p)
    return out


def add_policy(db: Session, code: str, title: str, category: str, text: str, source: str) -> int:
    """Adds a new policy or the next version of an existing one. Returns the version number."""
    prev = db.query(PolicyClause).filter(PolicyClause.policy_code == code).order_by(PolicyClause.version.desc()).first()
    version = (prev.version + 1) if prev else 1
    db.query(PolicyClause).filter(PolicyClause.policy_code == code).update({"active": False})
    for i, c in enumerate(split_clauses(text), 1):
        db.add(PolicyClause(policy_code=code, title=title, category=category, clause_no=i, text=c,
                            version=version, source=source))
    db.flush()
    return version


def retrieve(db: Session, query: str, category: Optional[str] = None, k: int = 3) -> List[dict]:
    """BM25 over active clauses. Clauses of the request's own category get a small boost."""
    clauses = db.query(PolicyClause).filter(PolicyClause.active == True).all()  # noqa: E712
    if not clauses:
        return []
    docs = [tokenize(c.title + " " + c.text) for c in clauses]
    avg = sum(len(d) for d in docs) / len(docs) or 1
    df = Counter(t for d in docs for t in set(d))
    q = tokenize(query)
    scored = []
    for c, d in zip(clauses, docs):
        tf, s = Counter(d), 0.0
        for t in q:
            if t in tf:
                idf = math.log(1 + (len(docs) - df[t] + 0.5) / (df[t] + 0.5))
                s += idf * tf[t] * 2.2 / (tf[t] + 1.2 * (0.25 + 0.75 * len(d) / avg))
        if category and c.category == category:
            s += 1.5
        scored.append((s, c))
    scored.sort(key=lambda x: -x[0])
    return [{"code": c.policy_code, "title": c.title, "category": c.category, "clause_no": c.clause_no,
             "text": c.text, "version": c.version, "score": round(s, 2)} for s, c in scored[:k] if s > 0]


def policy_summaries(db: Session) -> List[dict]:
    """Shape used by GET /policies (one row per active policy)."""
    rows = (db.query(PolicyClause).filter(PolicyClause.active == True)  # noqa: E712
            .order_by(PolicyClause.policy_code, PolicyClause.clause_no).all())
    out = {}
    for c in rows:
        p = out.setdefault(c.policy_code, {"id": c.policy_code, "category": c.category, "title": c.title,
                                           "version": c.version, "source": c.source, "clauses": []})
        p["clauses"].append({"clause_no": c.clause_no, "text": c.text})
    for p in out.values():
        p["rule"] = " ".join(f"({x['clause_no']}) {x['text']}" for x in p["clauses"])
    return list(out.values())
