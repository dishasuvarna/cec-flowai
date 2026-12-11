"""Pure, deterministic eligibility rules. No AI, no DB."""
from django.conf import settings


def evaluate(records, overall_min=None, subject_min=None):
    """records: iterable with .subject_code/.held/.attended. Returns (eligible, reasons, snapshot)."""
    p = settings.POLICY
    overall_min = p["MIN_ATTENDANCE_PERCENT"] if overall_min is None else overall_min
    subject_min = p["MIN_SUBJECT_ATTENDANCE_PERCENT"] if subject_min is None else subject_min
    records = list(records)
    if not records:
        return False, ["No attendance data available from IMS"], {"subjects": [], "overall": None}
    held = sum(r.held for r in records)
    att = sum(r.attended for r in records)
    overall = round(100 * att / held, 2) if held else 0.0
    reasons, subjects = [], []
    for r in records:
        pct = round(100 * r.attended / r.held, 2) if r.held else 0.0
        subjects.append({"subject": r.subject_code, "held": r.held, "attended": r.attended, "percent": pct})
        if pct < subject_min:
            reasons.append(f"{r.subject_code} attendance {pct}% < {subject_min}%")
    if overall < overall_min:
        reasons.append(f"Overall attendance {overall}% < {overall_min}%")
    return not reasons, reasons, {"subjects": subjects, "overall": overall}
