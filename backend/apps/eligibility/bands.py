"""Per-member attendance bands from every attendance source (HST-01 blueprint, flow 2 step 2).

Sources: the live IMS provider plus dated AttendanceSnapshot rows (IMS dashboard print, Form 11C shortage report).
The worst figure per subject across sources decides the band (conservative). Disagreements between sources are
reported as flags for the approver; they are never silently resolved.

Bands (thresholds in settings.POLICY, all placeholders until the college confirms):
  CLEAR     every subject >= ATTENDANCE_CLEAR_PERCENT
  WARN      lowest subject in [WARN, CLEAR)          -> shown to approvers
  ESCALATE  lowest subject < ATTENDANCE_WARN_PERCENT -> Dean approval is added to the chain
  BLOCK     lowest subject < ATTENDANCE_BLOCK_BELOW (only if configured) or no data at all
No AI is involved anywhere in this module.
"""
from collections import defaultdict
from decimal import Decimal

from django.conf import settings

CLEAR, WARN, ESCALATE, BLOCK = "CLEAR", "WARN", "ESCALATE", "BLOCK"
BAND_ORDER = {CLEAR: 0, WARN: 1, ESCALATE: 2, BLOCK: 3}


def _pct(v):
    return float(v) if isinstance(v, Decimal) else float(v)


def latest_snapshots(usn):
    """{source: {"as_of": date, "subjects": {code: pct}}} using the latest as_of per source."""
    from apps.ims.models import AttendanceSnapshot
    rows = AttendanceSnapshot.objects.filter(usn=usn).order_by("source", "-as_of")
    out = {}
    for r in rows:
        src = out.setdefault(r.source, {"as_of": r.as_of, "subjects": {}})
        if r.as_of == src["as_of"]:
            src["subjects"][r.subject_code] = _pct(r.percent)
    return out


def source_mismatches(usn, snaps=None, tolerance=None):
    """Compare the dashboard with Form 11C. Form 11C only lists shortages (< CLEAR), so a subject missing from it
    means 'no shortage reported'. Returns a list of human-readable flags."""
    from apps.ims.models import AttendanceSnapshot
    p = settings.POLICY
    tolerance = p["SNAPSHOT_MISMATCH_TOLERANCE"] if tolerance is None else tolerance
    clear = p["ATTENDANCE_CLEAR_PERCENT"]
    snaps = latest_snapshots(usn) if snaps is None else snaps
    dash, f11 = snaps.get("DASHBOARD"), snaps.get("FORM_11C")
    if not dash:
        return []
    if not f11 and not AttendanceSnapshot.objects.filter(source="FORM_11C").exists():
        return []  # no Form 11C loaded at all: nothing to compare against
    f11_subjects = (f11 or {}).get("subjects", {})
    flags = []
    for code in sorted(set(dash["subjects"]) | set(f11_subjects)):
        d, f = dash["subjects"].get(code), f11_subjects.get(code)
        if d is not None and f is not None and abs(d - f) > tolerance:
            flags.append(f"{code}: dashboard {d:g}% vs Form 11C {f:g}%")
        elif d is not None and f is None and d < clear:
            flags.append(f"{code}: dashboard shows {d:g}% (< {clear:g}%) but Form 11C lists no shortage")
        elif d is None and f is not None:
            flags.append(f"{code}: only in Form 11C ({f:g}%), not on the dashboard")
    return flags


def band_for(lowest):
    p = settings.POLICY
    if lowest is None:
        return BLOCK
    floor = p.get("ATTENDANCE_BLOCK_BELOW")
    if floor is not None and lowest < floor:
        return BLOCK
    if lowest < p["ATTENDANCE_WARN_PERCENT"]:
        return ESCALATE
    if lowest < p["ATTENDANCE_CLEAR_PERCENT"]:
        return WARN
    return CLEAR


def assess(usn, ims_records):
    """Returns dict(band, lowest, reasons, flags, snapshot). snapshot keeps every source so approvers see the evidence."""
    p = settings.POLICY
    ims_records = list(ims_records)
    per_subject = defaultdict(list)  # code -> [(source, pct)]
    held = sum(r.held for r in ims_records)
    attended = sum(r.attended for r in ims_records)
    for r in ims_records:
        if r.held:
            per_subject[r.subject_code].append(("IMS", round(100 * r.attended / r.held, 2)))
    snaps = latest_snapshots(usn)
    for src, s in snaps.items():
        for code, pct in s["subjects"].items():
            per_subject[code].append((src, pct))

    subjects, reasons = [], []
    for code in sorted(per_subject):
        vals = per_subject[code]
        worst_src, worst = min(vals, key=lambda x: x[1])
        subjects.append({"subject": code, "percent": worst, "worst_source": worst_src,
                         "sources": {s: v for s, v in vals}})
        if worst < p["ATTENDANCE_CLEAR_PERCENT"]:
            reasons.append(f"{code} {worst:g}% ({worst_src})")
    lowest = min((s["percent"] for s in subjects), default=None)
    band = band_for(lowest)
    if lowest is None:
        reasons = ["No attendance data available from IMS or snapshots"]
    flags = source_mismatches(usn, snaps)
    snapshot = {
        "subjects": subjects, "lowest": lowest,
        "overall": round(100 * attended / held, 2) if held else None,
        "sources": {src: str(s["as_of"]) for src, s in snaps.items()} | ({"IMS": "live"} if ims_records else {}),
        "band": band,
    }
    return {"band": band, "lowest": lowest, "reasons": reasons, "flags": flags, "snapshot": snapshot}
