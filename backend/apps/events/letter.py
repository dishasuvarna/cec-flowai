"""OD / permission letter with a QR verification code (HST-01 feature 38).

The QR encodes a signed token -> PUBLIC_BASE_URL/api/verify/od/<token>/. The token binds the application id to
the hash of its APPLICATION_FINALIZED audit record, so a forged or edited letter fails verification.
Built-in PDF fonts lack the rupee sign, so amounts are written as "Rs.".
"""
import io

import qrcode
from django.conf import settings
from django.core import signing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from apps.academics.missed import missed_classes
from apps.audit.models import AuditLog
from apps.workflow.service import ROLE_FLOW_STEP

ROLE_LABEL = {"CLASS_ADVISOR": "Class Advisor", "SUBJECT_FACULTY": "Subject Faculty", "TECH_COORD": "Tech. Coordinator",
              "MENTOR": "Mentor", "HOD": "HOD", "WARDEN": "Warden", "DEAN": "Dean", "PRINCIPAL": "Principal"}

SALT = "od-letter"


def final_record(app):
    return AuditLog.objects.filter(entity="EventApplication", entity_id=str(app.id),
                                   action="APPLICATION_FINALIZED").order_by("-id").first()


def make_token(app):
    rec = final_record(app)
    return signing.dumps({"a": app.id, "h": rec.hash[:16] if rec else ""}, salt=SALT)


def verify_token(token):
    """Returns (valid, app_or_None, reason)."""
    from .models import EventApplication
    try:
        data = signing.loads(token, salt=SALT)
    except signing.BadSignature:
        return False, None, "Signature invalid"
    app = EventApplication.objects.filter(pk=data.get("a")).first()
    if not app:
        return False, None, "Application not found"
    rec = final_record(app)
    if app.status != app.Status.APPROVED or not rec or rec.hash[:16] != data.get("h"):
        return False, app, "Application is not (or no longer) approved"
    return True, app, "Valid"


def verify_url(app):
    return f"{settings.PUBLIC_BASE_URL.rstrip('/')}/api/verify/od/{make_token(app)}/"


def _qr(url):
    buf = io.BytesIO()
    qrcode.make(url, box_size=6, border=1).save(buf, format="PNG")
    buf.seek(0)
    return Image(buf, width=32 * mm, height=32 * mm)


def build_letter_pdf(app):
    st = getSampleStyleSheet()
    small = st["BodyText"].clone("small", fontSize=8.5, leading=11)
    url = verify_url(app)
    rec = final_record(app)
    members = list(app.members.select_related("student__class_section").order_by("-is_lead", "student__usn"))
    steps = list(app.steps.select_related("approver"))
    missed = missed_classes(app)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=15 * mm,
                            bottomMargin=15 * mm, title=f"OD letter #{app.id}")
    grid = TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef2f7")),
                       ("FONTSIZE", (0, 0), (-1, -1), 8.5), ("VALIGN", (0, 0), (-1, -1), "TOP")])
    head = Table([[Paragraph(f"<b>{settings.COLLEGE_NAME}</b><br/>On-Duty (OD) Permission Letter<br/>"
                             f"<font size=8>Ref: CEC/OD/{app.created_at:%Y}/{app.id:05d}</font>", st["Title"]), _qr(url)]],
                 colWidths=[130 * mm, 40 * mm])
    head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    story = [head, Spacer(1, 4 * mm),
             Paragraph(f"The following student(s) are granted On-Duty permission to attend <b>{app.event_name}</b>, "
                       f"organised by <b>{app.organizer}</b>, from <b>{app.start_date:%d %b %Y}</b> to "
                       f"<b>{app.end_date:%d %b %Y}</b> ({app.mode.lower()}{', ' + app.venue if app.venue else ''}).",
                       st["BodyText"]), Spacer(1, 3 * mm)]

    # attendance is personal data and the letter is shown at the gate, so no attendance figures here
    rows = [["USN", "Name", "Class", "Hosteller"]] + [
        [m.student.usn, m.student.name + (" (lead)" if m.is_lead else ""), str(m.student.class_section),
         "Yes - outpass required" if m.student.is_hosteller else "No"] for m in members]
    t = Table(rows, colWidths=[30 * mm, 75 * mm, 25 * mm, 40 * mm]); t.setStyle(grid)
    story += [t, Spacer(1, 3 * mm)]
    if app.financial_support_requested:
        story.append(Paragraph(f"Financial support approved: Rs. {app.amount_requested}", st["BodyText"]))

    story.append(Paragraph(f"<b>Classes to be missed</b> ({missed['total_periods']} period(s); "
                           f"{missed['note'].lower()})", st["BodyText"]))
    if missed["periods"]:
        mrows = [["Date", "Time", "Class", "Subject", "Instructor(s)"]] + [
            [p["date"], f"{p['start']}-{p['end']}", p["section"], p["subject"], Paragraph(", ".join(p["faculty"]), small)]
            for p in missed["periods"][:40]]
        mt = Table(mrows, colWidths=[22 * mm, 22 * mm, 18 * mm, 22 * mm, 86 * mm]); mt.setStyle(grid)
        story.append(mt)
    story.append(Spacer(1, 3 * mm))

    arows = [["Step", "Role", "Approver", "Decision", "Date"]] + [
        [str(ROLE_FLOW_STEP[s.role]), ROLE_LABEL.get(s.role, s.role), Paragraph(s.approver.name, small), s.status,
         f"{s.acted_at:%d-%m-%Y %H:%M}" if s.acted_at else ""] for s in steps]
    at = Table(arows, colWidths=[12 * mm, 35 * mm, 70 * mm, 23 * mm, 30 * mm]); at.setStyle(grid)
    story += [Paragraph("<b>Approval record</b>", st["BodyText"]), at, Spacer(1, 4 * mm),
              Paragraph(f"Hostellers must carry the Warden's outpass and the college ID card. Scan the QR code to verify "
                        f"this letter. Audit record: {rec.hash[:16] if rec else '-'}. Generated electronically; no "
                        f"signature required.", small)]
    doc.build(story)
    return buf.getvalue()
