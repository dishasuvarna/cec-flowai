"""Deterministic routing + state machine. The ONLY code allowed to change approval state."""
from collections import defaultdict
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.academics.models import ClassAdvisorMapping, MentorMapping, RoleAssignment, TimetableEntry
from apps.audit.service import log
from apps.notifications.service import notify_parents
from .models import ApprovalStep

S = ApprovalStep.Status
STAGES = {"CLASS_ADVISOR": 1, "SUBJECT_FACULTY": 2, "TECH_COORD": 3, "MENTOR": 4, "HOD": 5, "DEAN": 6, "PRINCIPAL": 7}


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


def plan_chain(app):
    """Return [(stage, role, faculty, context, conditional)] in order. Pure routing, no AI."""
    members = list(app.members.select_related("student__class_section__department"))
    lead = next(m.student for m in members if m.is_lead)
    sections = {m.student.class_section for m in members}
    dept = lead.class_section.department
    plan = []

    adv = ClassAdvisorMapping.objects.filter(class_section=lead.class_section).select_related("advisor").first()
    if not adv:
        raise WorkflowConfigError(f"No Class Advisor mapped for {lead.class_section}")
    plan.append((1, "CLASS_ADVISOR", adv.advisor, str(lead.class_section), False))

    subj = defaultdict(set)  # faculty -> subject codes (timetable slots on event weekdays)
    for t in TimetableEntry.objects.filter(class_section__in=sections, weekday__in=_weekdays(app.start_date, app.end_date)
                                           ).select_related("faculty", "subject"):
        subj[t.faculty].add(t.subject.code)
    if not subj:
        raise WorkflowConfigError("No timetable entries found for the event dates")
    for f, codes in sorted(subj.items(), key=lambda x: x[0].id):
        plan.append((2, "SUBJECT_FACULTY", f, ",".join(sorted(codes)), False))

    plan.append((3, "TECH_COORD", _role("TECH_COORD", dept), "", False))

    mentors = {mm.mentor for mm in MentorMapping.objects.filter(student__in=[m.student for m in members]).select_related("mentor")}
    if not mentors:
        raise WorkflowConfigError("No Mentor mapped for team members")
    for mt in sorted(mentors, key=lambda x: x.id):
        plan.append((4, "MENTOR", mt, "", False))

    plan.append((5, "HOD", _role("HOD", dept), "", False))

    if app.financial_support_requested:
        p = settings.POLICY
        if app.amount_requested > p["DEAN_REQUIRED_ABOVE_AMOUNT"]:
            plan.append((6, "DEAN", _role("DEAN"), "financial support", True))
        if app.amount_requested > p["PRINCIPAL_REQUIRED_ABOVE_AMOUNT"]:
            plan.append((7, "PRINCIPAL", _role("PRINCIPAL"), "financial support", True))
    return plan


@transaction.atomic
def build_chain(app):
    plan = plan_chain(app)
    first = min(p[0] for p in plan)
    for stage, role, fac, ctx, cond in plan:
        ApprovalStep.objects.create(application=app, stage=stage, role=role, approver=fac, context=ctx,
                                    is_conditional=cond, status=S.PENDING if stage == first else S.WAITING)
    log(None, "WORKFLOW_BUILT", "EventApplication", app.id, {"steps": [(p[0], p[1], p[2].employee_id) for p in plan]})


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
    log(user, f"STEP_{step.status}", "ApprovalStep", step.id, {"role": step.role, "application": app.id, "remarks": remarks})

    if decision == "REJECT":
        app.steps.filter(status__in=[S.WAITING, S.PENDING]).update(status=S.SKIPPED)
        app.status = app.Status.REJECTED
        app.save(update_fields=["status"])
        notify_parents(app, "REJECTED")
        return step

    if app.steps.filter(stage=step.stage).exclude(status=S.APPROVED).exists():
        return step  # others in same stage still pending
    nxt = app.steps.filter(status=S.WAITING).order_by("stage").first()
    if nxt:
        app.steps.filter(stage=nxt.stage, status=S.WAITING).update(status=S.PENDING)
    else:
        app.status = app.Status.APPROVED
        app.save(update_fields=["status"])
        log(None, "APPLICATION_APPROVED", "EventApplication", app.id, {})
        notify_parents(app, "APPROVED")
    return step
