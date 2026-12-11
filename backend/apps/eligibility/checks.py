"""Deterministic validator checks for an external-event (OD) application. No LLM decides any of these.

Each check returns {"code", "level", "message", "source"} where level is PASS | WARN | INFO.
WARN items are shown to every approver and become tasks; they never auto-reject (a human decides).
Sources cite the document the rule comes from; PLACEHOLDER rules are marked so.
"""
from datetime import date, timedelta

from django.conf import settings

HOSTEL_SRC = "CEC Hostel Rules (12.08.2016)"
GENERAL_SRC = "CEC General Instructions / Instructions to Parents"


def office_working_days(after, before):
    """Office working days strictly between two dates. Office is closed to students on Saturdays (General
    Instructions) and on Sundays. Holidays are not known yet (no academic calendar in the dataset)."""
    n, d = 0, after + timedelta(days=1)
    while d < before:
        if d.weekday() < 5:
            n += 1
        d += timedelta(days=1)
    return n


def _event_type(app):
    if app.event_type and app.event_type != "OTHER":
        return app.event_type
    return (app.ai_advisory or {}).get("event_type") or "OTHER"


def run_checks(app, today=None):
    p = settings.POLICY
    today = today or date.today()
    members = list(app.members.select_related("student"))
    out = []

    # Lead time in office working days (feature 20)
    wd = office_working_days(today, app.start_date)
    need = p["MIN_LEAD_WORKING_DAYS"]
    out.append({"code": "LEAD_TIME", "level": "PASS" if wd >= need else "WARN",
                "message": f"{wd} office working day(s) before the event; {need} expected"
                           + ("" if wd >= need else " - short notice, approvers may not finish in time"),
                "source": "PLACEHOLDER lead-time rule (Mon-Fri office days)"})

    # Hostel outpass and curfew (feature 35)
    hostellers = sorted(m.student.usn for m in members if m.student.is_hosteller)
    if hostellers and app.mode == "OFFLINE":
        days = (app.start_date - today).days
        lim = p["HOSTEL_OUTPASS_DAYS"]
        out.append({"code": "HOSTEL_OUTPASS", "level": "WARN",
                    "message": f"Outpass from the Warden needed for {', '.join(hostellers)}; written application "
                               f"at least {lim} days before the outing"
                               + (f" - only {days} day(s) left" if days < lim else ""),
                    "source": HOSTEL_SRC})
        if app.end_date > app.start_date:
            out.append({"code": "OVERNIGHT", "level": "WARN",
                        "message": "Multi-day offline event: hostellers must be in the hostel by 9:30 PM unless on "
                                   "outpass; parent consent required for overnight stay",
                        "source": HOSTEL_SRC})
    elif hostellers:
        out.append({"code": "HOSTEL_OUTPASS", "level": "PASS", "message": "Online event: no outpass needed",
                    "source": HOSTEL_SRC})

    # Device rule (feature 36): camera phones are not permitted for students
    if _event_type(app) in ("HACKATHON", "COMPETITION", "WORKSHOP"):
        out.append({"code": "DEVICE_EXEMPTION", "level": "WARN",
                    "message": "Rules say camera phones are not permitted for students; this event likely needs "
                               "laptops/phones - device exemption to be granted by the approver (confirm actual rule)",
                    "source": GENERAL_SRC})

    # Attendance summary from the band engine (feature 32)
    by_band = {}
    for m in members:
        by_band.setdefault(m.attendance_band, []).append(m.student.usn)
    if by_band.get("ESCALATE"):
        out.append({"code": "ATTENDANCE", "level": "WARN",
                    "message": f"Below {p['ATTENDANCE_WARN_PERCENT']:g}% in a subject: {', '.join(by_band['ESCALATE'])} "
                               "- escalated to the Dean", "source": "PLACEHOLDER attendance bands"})
    if by_band.get("WARN"):
        out.append({"code": "ATTENDANCE", "level": "WARN",
                    "message": f"{p['ATTENDANCE_WARN_PERCENT']:g}-{p['ATTENDANCE_CLEAR_PERCENT']:g}% in a subject: "
                               f"{', '.join(by_band['WARN'])}", "source": "PLACEHOLDER attendance bands"})
    mism = [(m.student.usn, f) for m in members for f in (m.attendance_flags or [])]
    if mism:
        out.append({"code": "SNAPSHOT_MISMATCH", "level": "WARN",
                    "message": "Attendance sources disagree: " + "; ".join(f"{u} {f}" for u, f in mism),
                    "source": "IMS dashboard vs Form 11C"})
    return out
