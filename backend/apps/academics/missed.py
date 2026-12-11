"""Missed-class calculator (HST-01 feature 33): event dates x section timetable -> exact periods, subjects
and instructors each team member will miss. Pure SQL over TimetableEntry, no AI.

Limitations (no academic calendar in the dataset yet): holidays and exam days are not excluded, Sundays are.
"""
from collections import defaultdict
from datetime import timedelta

from .models import TimetableEntry

DAY = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MAX_DAYS = 14


def missed_classes(app):
    members = list(app.members.select_related("student__class_section"))
    usns_by_section = defaultdict(list)
    for m in members:
        usns_by_section[m.student.class_section].append(m.student.usn)
    sections = list(usns_by_section)

    entries_by_day = defaultdict(list)
    for t in (TimetableEntry.objects.filter(class_section__in=sections)
              .select_related("subject", "faculty", "class_section").order_by("start")):
        entries_by_day[t.weekday].append(t)

    periods, d, n = [], app.start_date, 0
    while d <= app.end_date and n < MAX_DAYS:
        n += 1
        if d.weekday() != 6:
            slots = {}
            for t in entries_by_day[d.weekday()]:
                key = (t.class_section_id, t.start, t.end, t.subject_id)
                p = slots.setdefault(key, {
                    "date": str(d), "day": DAY[d.weekday()], "section": str(t.class_section),
                    "start": t.start.strftime("%H:%M"), "end": t.end.strftime("%H:%M"),
                    "subject": t.subject.code, "subject_name": t.subject.name, "faculty": [], "faculty_ids": [],
                    "usns": sorted(usns_by_section[t.class_section])})
                if t.faculty.name not in p["faculty"]:
                    p["faculty"].append(t.faculty.name)
                    p["faculty_ids"].append(t.faculty_id)
            periods.extend(sorted(slots.values(), key=lambda x: (x["section"], x["start"])))
        d += timedelta(days=1)

    by_subject = defaultdict(int)
    for p in periods:
        by_subject[p["subject"]] += 1
    return {"periods": periods, "total_periods": len(periods), "by_subject": dict(sorted(by_subject.items())),
            "truncated": app.end_date >= app.start_date + timedelta(days=MAX_DAYS),
            "note": "Holidays/exam days not excluded (academic calendar not loaded)"}


def periods_by_faculty(missed):
    """{faculty_id: [period, ...]} for the per-instructor notices."""
    out = defaultdict(list)
    for p in missed["periods"]:
        for fid in p["faculty_ids"]:
            out[fid].append({k: p[k] for k in ("date", "day", "section", "start", "end", "subject", "usns")})
    return out
