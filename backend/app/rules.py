"""All the eligibility rules live here, so they are easy to read and test."""
from datetime import timedelta

from sqlalchemy.orm import Session

from .config import ATTENDANCE_MIN, MAX_HACKATHONS_PER_SEM
from .models import Attendance, Hackathon, Subject, Team, TeamMember, Timetable


def dates_overlap(s1, e1, s2, e2) -> bool:
    return s1 <= e2 and s2 <= e1


def weekdays_between(start, end) -> set:
    days, d = set(), start
    while d <= end and len(days) < 7:
        days.add(d.weekday())
        d += timedelta(days=1)
    return days


def affected_subject_ids(db: Session, start, end) -> set:
    """Subjects that have a class on at least one day of the hackathon."""
    wd = weekdays_between(start, end)
    rows = db.query(Timetable.subject_id).filter(Timetable.weekday.in_(wd)).distinct().all()
    return {r[0] for r in rows}


def find_overlap(db: Session, usn: str, start, end, exclude_team_id=None):
    """Return another active team of this student whose dates overlap, else None."""
    q = (db.query(Team)
         .join(TeamMember, TeamMember.team_id == Team.id)
         .filter(TeamMember.usn == usn,
                 TeamMember.status.in_(["invited", "accepted"]),
                 Team.status.notin_(["rejected"])))
    if exclude_team_id:
        q = q.filter(Team.id != exclude_team_id)
    for t in q.all():
        if dates_overlap(start, end, t.start_date, t.end_date):
            return t
    return None


def count_hackathons(db: Session, usn: str, semester: str, exclude_team_id=None) -> int:
    q = (db.query(Team)
         .join(TeamMember, TeamMember.team_id == Team.id)
         .join(Hackathon, Hackathon.id == Team.hackathon_id)
         .filter(TeamMember.usn == usn,
                 TeamMember.status == "accepted",
                 Team.status.in_(["approved", "completed"]),
                 Hackathon.semester == semester))
    if exclude_team_id:
        q = q.filter(Team.id != exclude_team_id)
    return q.count()


def member_check(db: Session, usn: str, team: Team):
    """
    Returns (flag, reasons, subject_ids)
      flag = ok            -> normal (fast) route
             needs_meeting -> low attendance OR already did max hackathons: meet CA/TG first
             blocked       -> low attendance AND already did max hackathons: not allowed
    subject_ids = subjects of this student that have a class on the hackathon days
    """
    hack = db.get(Hackathon, team.hackathon_id)
    affected = affected_subject_ids(db, team.start_date, team.end_date)
    rows = db.query(Attendance).filter(Attendance.usn == usn).all()
    mine = [r for r in rows if r.subject_id in affected]

    reasons, low = [], []
    if not rows:
        low_flag = True
        reasons.append("No attendance data found")
    else:
        for r in mine:
            if r.percent < ATTENDANCE_MIN:
                code = db.get(Subject, r.subject_id).code
                low.append(f"{code} {r.percent:g}%")
        low_flag = bool(low)
        if low:
            reasons.append("Attendance below %g%%: %s" % (ATTENDANCE_MIN, ", ".join(low)))

    count = count_hackathons(db, usn, hack.semester, exclude_team_id=team.id)
    over_flag = count >= MAX_HACKATHONS_PER_SEM
    if over_flag:
        reasons.append(f"Already attended {count} hackathons this semester")

    if low_flag and over_flag:
        flag = "blocked"
    elif low_flag or over_flag:
        flag = "needs_meeting"
    else:
        flag = "ok"
    return flag, reasons, [r.subject_id for r in mine]
