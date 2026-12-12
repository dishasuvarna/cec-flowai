"""Calendar Agent: iCalendar (.ics) for approved hackathons, so they land in Google / Outlook / Apple calendars."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Iterable

import jwt
from sqlalchemy.orm import Session

from .config import SECRET_KEY
from .models import Hackathon, Team, TeamMember, User


def _esc(s: str) -> str:
    return (s or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    out = []
    while len(line.encode()) > 74:
        cut = 74
        while len(line[:cut].encode()) > 74:
            cut -= 1
        out.append(line[:cut])
        line = " " + line[cut:]
    out.append(line)
    return "\r\n".join(out)


def build_ics(teams: Iterable[Team], db: Session, cal_name: str = "FlowAI hackathons") -> str:
    now = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//CEC FlowAI//Hackathon calendar//EN",
             "CALSCALE:GREGORIAN", f"X-WR-CALNAME:{_esc(cal_name)}"]
    for t in teams:
        h = db.get(Hackathon, t.hackathon_id)
        status = {"approved": "CONFIRMED", "completed": "CONFIRMED"}.get(t.status, "TENTATIVE")
        lines += ["BEGIN:VEVENT", f"UID:team-{t.id}@flowai.cec", f"DTSTAMP:{now}",
                  f"DTSTART;VALUE=DATE:{t.start_date:%Y%m%d}",
                  f"DTEND;VALUE=DATE:{(t.end_date + timedelta(days=1)):%Y%m%d}",   # end date is exclusive
                  f"SUMMARY:{_esc(h.name if h else 'Hackathon')} ({_esc(t.name)})",
                  f"DESCRIPTION:{_esc(f'Team {t.name}. Permission status: {t.status}.')}",
                  f"LOCATION:{_esc(h.organizer or '') if h else ''}", f"STATUS:{status}", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(x) for x in lines) + "\r\n"


def teams_for_user(db: Session, user: User):
    """Students: their own teams. Staff: approved teams of the students they mentor (TG or CA)."""
    live = ["in_review", "approved", "completed"]
    if user.role == "student":
        q = (db.query(Team).join(TeamMember, TeamMember.team_id == Team.id)
             .filter(TeamMember.usn == user.usn, TeamMember.status == "accepted", Team.status.in_(live)))
    elif user.role in ("hod", "coordinator"):
        q = db.query(Team).filter(Team.status.in_(["approved", "completed"]))
    else:
        usns = [u.usn for u in db.query(User).filter((User.tg_id == user.id) | (User.ca_id == user.id)) if u.usn]
        q = (db.query(Team).join(TeamMember, TeamMember.team_id == Team.id)
             .filter(TeamMember.usn.in_(usns or ["-"]), TeamMember.status == "accepted",
                     Team.status.in_(["approved", "completed"])))
    return q.distinct().all()


def feed_token(user_id: int) -> str:
    """Long-lived, read-only token for a calendar subscription URL (cannot be used to log in)."""
    return jwt.encode({"sub": str(user_id), "purpose": "calendar",
                       "exp": datetime.utcnow() + timedelta(days=730)}, SECRET_KEY, algorithm="HS256")


def user_from_feed_token(db: Session, token: str):
    try:
        data = jwt.decode(token, SECRET_KEY, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    if data.get("purpose") != "calendar":
        return None
    return db.get(User, int(data["sub"]))
