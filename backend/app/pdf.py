"""Generates the 2-page permission letter PDF (page 1 letter, page 2 details)."""
from datetime import date

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .config import LETTER_DIR
from .models import Approval, Attendance, Hackathon, Subject, Team, TeamMember, User


def generate_letter(db, team: Team) -> str:
    hack = db.get(Hackathon, team.hackathon_id)
    members = (db.query(TeamMember)
               .filter(TeamMember.team_id == team.id, TeamMember.status == "accepted").all())
    users = {u.usn: u for u in db.query(User).filter(User.usn.in_([m.usn for m in members])).all()}

    path = LETTER_DIR / f"team_{team.id}.pdf"
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                            topMargin=2 * cm, bottomMargin=2 * cm)
    st = getSampleStyleSheet()
    body = st["BodyText"]
    body.leading = 16
    story = []

    # ---------- Page 1: the letter ----------
    story += [
        Paragraph("<b>Canara Engineering College, Bantwal</b>", st["Title"]),
        Paragraph("Department of Computer Science and Engineering", st["Heading3"]),
        Spacer(1, 12),
        Paragraph(f"Date: {date.today():%d-%m-%Y}", body),
        Spacer(1, 12),
        Paragraph("To,<br/>The Class Advisor and Teacher Guardian,<br/>Department of CSE", body),
        Spacer(1, 12),
        Paragraph(f"<b>Subject: Permission to participate in {hack.name}</b>", body),
        Spacer(1, 12),
        Paragraph("Respected Sir/Madam,", body),
        Spacer(1, 6),
        Paragraph(
            f"The team <b>{team.name}</b> consisting of {len(members)} student(s) has been approved "
            f"to participate in <b>{hack.name}</b>"
            f"{' organised by ' + hack.organizer if hack.organizer else ''} "
            f"from <b>{team.start_date:%d-%m-%Y}</b> to <b>{team.end_date:%d-%m-%Y}</b>.", body),
        Spacer(1, 6),
        Paragraph(
            "The request has been approved by the respective subject teachers, Teacher Guardian, "
            "Class Advisor and the Head of the Department through the institutional workflow portal. "
            "The approval trail is attached on the next page. Kindly take this letter on record and "
            "mark the students as on-duty for the above dates.", body),
        Spacer(1, 18),
        Paragraph("Thanking you,<br/>Team " + team.name, body),
        Spacer(1, 40),
        Paragraph("Head of the Department (digitally approved through portal)", body),
        PageBreak(),
    ]

    # ---------- Page 2: team + approval trail ----------
    story.append(Paragraph("Team details", st["Heading2"]))
    rows = [["USN", "Name", "Email", "Phone", "Min attendance"]]
    for m in members:
        u = users.get(m.usn)
        att = db.query(Attendance).filter(Attendance.usn == m.usn).all()
        low = min((a.percent for a in att), default=None)
        rows.append([m.usn, u.name if u else "", u.email if u else "",
                     u.phone if u and u.phone else "", f"{low:g}%" if low is not None else "-"])
    t = Table(rows, repeatRows=1, colWidths=[3 * cm, 3.5 * cm, 5 * cm, 2.6 * cm, 2.4 * cm])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                           ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                           ("FONTSIZE", (0, 0), (-1, -1), 8)]))
    story += [t, Spacer(1, 18), Paragraph("Approval trail", st["Heading2"])]

    trail = [["Stage", "Approved by", "Status", "Comment"]]
    for a in db.query(Approval).filter(Approval.team_id == team.id, Approval.status != "cancelled") \
            .order_by(Approval.id).all():
        who = db.get(User, a.assignee_id)
        label = a.stage.upper() + (f" ({a.subjects})" if a.subjects else "")
        trail.append([label, who.name if who else "", a.status, (a.comment or "")[:60]])
    t2 = Table(trail, repeatRows=1, colWidths=[4 * cm, 4 * cm, 2.6 * cm, 5.9 * cm])
    t2.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                            ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                            ("FONTSIZE", (0, 0), (-1, -1), 8)]))
    story.append(t2)

    doc.build(story)
    return str(path)
