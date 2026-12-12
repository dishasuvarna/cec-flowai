"""Certificate Verification Agent: reads an uploaded certificate and checks it belongs to this student
and this event. Unreadable files (scans, photos) are not rejected: they are left for the coordinator."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Tuple

from sqlalchemy.orm import Session

from .models import CertificateCheck, Hackathon, Team, User

AGENT = "Certificate Verification Agent"
_STOP = {"the", "of", "and", "for", "in", "at", "a", "an", "2025", "2026", "2027", "hackathon", "event"}


def _text(path: str) -> str:
    p = Path(path)
    if p.suffix.lower() != ".pdf":
        return ""
    try:
        import pdfplumber
        with pdfplumber.open(str(p)) as pdf:
            return "\n".join((pg.extract_text() or "") for pg in pdf.pages[:3])
    except Exception:
        return ""


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", s.lower())


def check_text(text: str, student_name: str, usn: str, event_name: str) -> Tuple[bool, str]:
    """Pure function so the matching rules are easy to test."""
    if len(text.strip()) < 20:
        return False, "Could not read text from the file (scan or photo): coordinator will check it"
    t = _norm(text)
    name_words = [w for w in _norm(student_name).split() if len(w) > 1]
    hit = sum(1 for w in name_words if re.search(rf"\b{re.escape(w)}\b", t))
    name_ok = bool(name_words) and (hit / len(name_words) >= 0.6 or usn.lower() in t.replace(" ", ""))
    ev_words = [w for w in _norm(event_name).split() if w not in _STOP and len(w) > 2]
    ev_hit = sum(1 for w in ev_words if re.search(rf"\b{re.escape(w)}\b", t))
    event_ok = (not ev_words) or ev_hit / len(ev_words) >= 0.5
    if name_ok and event_ok:
        return True, f"Name and event found in the certificate ({hit}/{len(name_words)} name words, {ev_hit}/{len(ev_words)} event words)"
    problems = []
    if not name_ok:
        problems.append("student name not found")
    if not event_ok:
        problems.append("event name not found")
    return False, "Needs a human look: " + " and ".join(problems)


def verify(db: Session, team: Team, usn: str, path: str) -> CertificateCheck:
    st = db.query(User).filter(User.usn == usn).first()
    h = db.get(Hackathon, team.hackathon_id)
    ok, notes = check_text(_text(path), st.name if st else "", usn, h.name if h else "")
    db.query(CertificateCheck).filter_by(team_id=team.id, usn=usn).delete()
    chk = CertificateCheck(team_id=team.id, usn=usn, verified=ok, notes=notes)
    db.add(chk)
    db.flush()
    return chk
