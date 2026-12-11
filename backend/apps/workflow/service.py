"""Deterministic routing + state machine. The ONLY code allowed to change approval state.

The institutional flow has 9 steps (see FLOW). Steps 1, 2 and 9 are system steps (no human approver);
steps 3-8 are human approvals stored as ApprovalStep rows.

ApprovalStep.stage is the *execution order* of human approvals (3..9). Dean (8) and Principal (9) both
belong to flow step 8 ("Dean / Principal") and run one after the other; use ROLE_FLOW_STEP to map a
role to its flow step for display.
"""
from collections import defaultdict
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.academics.models import ClassAdvisorMapping, MentorMapping, RoleAssignment, TimetableEntry
from apps.audit.models import AuditLog
from apps.audit.service import log
from apps.notifications.service import notify_od_staff, notify_parents
from .models import ApprovalStep

S = ApprovalStep.Status

# (step no, key, label) - the official 9-step flow
FLOW = [
    (1, "SUBMISSION", "Team application submitted"),
    (2, "IMS_ATTENDANCE", "Automatic attendance verification (IMS)"),
    (3, "CLASS_ADVISOR", "Academic / Class Advisor verification"),
    (4, "SUBJECT_FACULTY", "Subject-wise faculty verification"),
    (5, "TECH_COORD", "Technical Coordinator"),
    (6, "MENTOR", "Mentor"),
    (7, "HOD", "HOD - final departmental approval"),
    (8, "DEAN_PRINCIPAL", "Dean / Principal / Warden (finance, attendance escalation, hostel)"),
    (9, "FINAL", "Final notification and audit record"),
]
# execution order of human approvals (ApprovalStep.stage)
STAGES = {"CLASS_ADVISOR": 3, "SUBJECT_FACULTY": 4, "TECH_COORD": 5, "MENTOR": 6, "HOD": 7, "WARDEN": 8, "DEAN": 8,
          "PRINCIPAL": 9}
# role -> flow step number (what the user sees)
ROLE_FLOW_STEP = {"CLASS_ADVISOR": 3, "SUBJECT_FACULTY": 4, "TECH_COORD": 5, "MENTOR": 6, "HOD": 7, "WARDEN": 8, "DEAN": 8,
                  "PRINCIPAL": 8}
SPECIAL_ORDER = ("WARDEN", "DEAN", "PRINCIPAL")


class WorkflowConfigError(Exception):
    pass


class ApprovalError(Exception):
    pass


def _weekdays(start, end):
    d, out = start, set()
    while d <= end and len(out) < 7:
        out.add(d.weekday()); d += timedelta(days=1)
    return out


def _role(role, dept=None):
    qs = RoleAssignment.objects.filter(role=role)
    if dept is not None:
        qs = qs.filter(department=dept)
    ra = qs.select_related("faculty").first()
    if not ra:
        raise WorkflowConfigError(f"No {role} configured" + (f" for {dept}" if dept else ""))
    return ra.faculty


def special_approval_reasons(app):
    """Why step 8 applies. Returns {role: reason} for WARDEN / DEAN / PRINCIPAL. Deterministic rules only:
      * financial support above the configured amounts -> Dean and/or Principal
      * a member in the ESCALATE attendance band (below ATTENDANCE_WARN_PERCENT) -> Dean
      * hostellers attending an offline event -> Warden (outpass)"""
    needed = {}

    def add(role, reason):
        needed[role] = f"{needed[role]}; {reason}" if role in needed else reason

    p = settings.POLICY
    if app.financial_support_requested:
        if app.amount_requested > p["DEAN_REQUIRED_ABOVE_AMOUNT"]:
            add("DEAN", "financial support")
        if app.amount_requested > p["PRINCIPAL_REQUIRED_ABOVE_AMOUNT"]:
            add("PRINCIPAL", "financial support")
    members = list(app.members.select_related("student"))
    low = sorted(m.student.usn for m in members if m.attendance_band == "ESCALATE")
    if low:
        add("DEAN", f"attendance below {p['ATTENDANCE_WARN_PERCENT']:g}%: {', '.join(low)}")
    hostel = sorted(m.student.usn for m in members if m.student.is_hosteller)
    if hostel and app.mode == "OFFLINE":
        add("WARDEN", f"hostel outpass: {', '.join(hostel)}")
    return {r: needed[r] for r in SPECIAL_ORDER if r in needed}


def plan_chain(app):
    """Return [(stage, role, faculty, context, conditional)] in order. Pure routing, no AI."""
    members = list(app.members.select_related("student__class_section__department"))
    lead = next(m.student for m in members if m.is_lead)
    sections = {m.student.class_section for m in members}
    dept = lead.class_section.department
    plan = []

    # Step 3 - Class Advisor of EVERY participating student's class (one approval per advisor)
    by_adv = defaultdict(list)  # advisor -> ["5A: USN1, USN2"]
    for sec in sorted(sections, key=lambda s: s.id):
        mapping = ClassAdvisorMapping.objects.filter(class_section=sec).select_related("advisor").first()
        if not mapping:
            raise WorkflowConfigError(f"No Class Advisor mapped for {sec}")
        usns = sorted(m.student.usn for m in members if m.student.class_section_id == sec.id)
        by_adv[mapping.advisor].append(f"{sec}: {', '.join(usns)}")
    for adv, ctx in sorted(by_adv.items(), key=lambda x: x[0].id):
        plan.append((STAGES["CLASS_ADVISOR"], "CLASS_ADVISOR", adv, "; ".join(ctx), False))

    # Step 4 - subject faculty, from the timetable slots on the event weekdays
    subj = defaultdict(set)
    for t in TimetableEntry.objects.filter(class_section__in=sections, weekday__in=_weekdays(app.start_date, app.end_date)
                                           ).select_related("faculty", "subject"):
        subj[t.faculty].add(t.subject.code)
    if not subj:
        raise WorkflowConfigError("No timetable entries found for the event dates")
    for f, codes in sorted(subj.items(), key=lambda x: x[0].id):
        plan.append((STAGES["SUBJECT_FACULTY"], "SUBJECT_FACULTY", f, ",".join(sorted(codes)), False))

    # Step 5 - Technical Coordinator (lead's department)
    plan.append((STAGES["TECH_COORD"], "TECH_COORD", _role("TECH_COORD", dept), "", False))

    # Step 6 - Mentor(s) of the team members
    mentors = {mm.mentor for mm in MentorMapping.objects.filter(student__in=[m.student for m in members]).select_related("mentor")}
    if not mentors:
        raise WorkflowConfigError("No Mentor mapped for team members")
    for mt in sorted(mentors, key=lambda x: x.id):
        plan.append((STAGES["MENTOR"], "MENTOR", mt, "", False))

    # Step 7 - HOD
    plan.append((STAGES["HOD"], "HOD", _role("HOD", dept), "", False))

    # Step 8 - Warden / Dean / Principal, only when a special requirement applies
    for role, reason in special_approval_reasons(app).items():
        plan.append((STAGES[role], role, _role(role), reason, True))
    return plan


@transaction.atomic
def build_chain(app):
    plan = plan_chain(app)
    first, now = min(p[0] for p in plan), timezone.now()
    for stage, role, fac, ctx, cond in plan:
        opened = stage == first
        ApprovalStep.objects.create(application=app, stage=stage, role=role, approver=fac, context=ctx[:100],
                                    is_conditional=cond, status=S.PENDING if opened else S.WAITING,
                                    pending_since=now if opened else None)
    log(None, "WORKFLOW_BUILT", "EventApplication", app.id,
        {"steps": [(ROLE_FLOW_STEP[p[1]], p[1], p[2].employee_id) for p in plan]})


def record_ims_verification(app):
    """Flow step 2: audit the automatic IMS attendance check that gated submission."""
    members = list(app.members.select_related("student"))
    log(None, "IMS_ATTENDANCE_VERIFIED", "EventApplication", app.id, {
        "all_eligible": all(m.eligible for m in members),
        "members": [{"usn": m.student.usn, "eligible": m.eligible, "overall": (m.attendance_snapshot or {}).get("overall")}
                    for m in members]})


def finalize(app, outcome):
    """Flow step 9: set the final status, notify students/parents and write the closing audit record."""
    app.status = outcome
    app.save(update_fields=["status"])
    sent = notify_parents(app, outcome)
    staff = notify_od_staff(app) if outcome == app.Status.APPROVED else 0
    summary = [{"step": ROLE_FLOW_STEP[s.role], "role": s.role, "approver": s.approver.employee_id, "status": s.status,
                "remarks": s.remarks} for s in app.steps.select_related("approver")]
    log(None, "APPLICATION_FINALIZED", "EventApplication", app.id,
        {"outcome": outcome, "notifications_queued": sent, "staff_notices_queued": staff, "steps": summary})


@transaction.atomic
def act(step_id, user, decision, remarks=""):
    step = ApprovalStep.objects.select_for_update().select_related("application", "approver__user").get(pk=step_id)
    if step.approver.user_id != user.id:
        raise ApprovalError("You are not the assigned approver")
    if step.status != S.PENDING:
        raise ApprovalError("Step is not pending")
    if decision not in ("APPROVE", "REJECT"):
        raise ApprovalError("Decision must be APPROVE or REJECT")
    if decision == "REJECT" and not remarks.strip():
        raise ApprovalError("Remarks required when rejecting")

    app = step.application
    step.status = S.APPROVED if decision == "APPROVE" else S.REJECTED
    step.remarks, step.acted_at = remarks, timezone.now()
    step.save()
    log(user, f"STEP_{step.status}", "ApprovalStep", step.id,
        {"role": step.role, "flow_step": ROLE_FLOW_STEP[step.role], "application": app.id, "remarks": remarks})

    if decision == "REJECT":
        app.steps.filter(status__in=[S.WAITING, S.PENDING]).update(status=S.SKIPPED)
        finalize(app, app.Status.REJECTED)
        return step

    if app.steps.filter(stage=step.stage).exclude(status=S.APPROVED).exists():
        return step  # others in same stage still pending
    nxt = app.steps.filter(status=S.WAITING).order_by("stage").first()
    if nxt:
        app.steps.filter(stage=nxt.stage, status=S.WAITING).update(status=S.PENDING, pending_since=timezone.now())
    else:
        finalize(app, app.Status.APPROVED)
    return step


def build_flow(app):
    """The 9-step timeline for display: system steps derived from the application, human steps from ApprovalStep."""
    steps = list(app.steps.select_related("approver"))
    members = list(app.members.select_related("student"))
    final = AuditLog.objects.filter(entity="EventApplication", entity_id=str(app.id), action="APPLICATION_FINALIZED").first()
    out = []
    for no, key, label in FLOW:
        item = {"step": no, "key": key, "label": label, "status": "WAITING", "detail": "", "acted_at": None, "approvals": []}
        if key == "SUBMISSION":
            lead = next((m.student.usn for m in members if m.is_lead), app.applicant.usn)
            item.update(status="DONE", acted_at=app.created_at, detail=f"Lead {lead}, {len(members)} member(s)")
        elif key == "IMS_ATTENDANCE":
            ok = sum(1 for m in members if m.eligible)
            bands = {}
            for m in members:
                bands[m.attendance_band] = bands.get(m.attendance_band, 0) + 1
            band_txt = ", ".join(f"{v} {k.lower()}" for k, v in sorted(bands.items()))
            flags = sum(len(m.attendance_flags or []) for m in members)
            item.update(status="DONE" if ok == len(members) else "FAILED", acted_at=app.created_at,
                        detail=f"{ok}/{len(members)} members allowed ({band_txt})"
                               + (f"; {flags} source mismatch(es) flagged" if flags else ""))
        elif key == "FINAL":
            if final:
                item.update(status="DONE", acted_at=final.ts,
                            detail=f"{app.status}; notifications sent; audit record {final.hash[:10]}")
        else:
            group = [s for s in steps if ROLE_FLOW_STEP[s.role] == no]
            item["approvals"] = [{"id": s.id, "role": s.role, "approver": s.approver.name, "status": s.status,
                                  "remarks": s.remarks, "context": s.context, "acted_at": s.acted_at} for s in group]
            sts = {s.status for s in group}
            if not group:
                item.update(status="NOT_REQUIRED", detail="No financial support, attendance escalation or hostel outpass")
            elif S.REJECTED in sts:
                item["status"] = "REJECTED"
            elif sts == {S.APPROVED}:
                item["status"] = "APPROVED"
            elif sts == {S.SKIPPED}:
                item["status"] = "SKIPPED"
            elif S.PENDING in sts or (S.APPROVED in sts and S.WAITING in sts):
                item["status"] = "PENDING"
            done = [s.acted_at for s in group if s.acted_at]
            if done:
                item["acted_at"] = max(done)
        out.append(item)
    return out
