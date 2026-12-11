"""SLA reminders and escalation (HST-01 feature 12). Run `python manage.py sla_tick` from cron / Task Scheduler
every few minutes (or `sla_tick --loop 300`). Nothing here approves or rejects: it only reminds and escalates
to a human. Hours per role come from settings.POLICY["SLA_HOURS"] (placeholders)."""
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.academics.models import RoleAssignment
from apps.accounts.models import User
from apps.audit.service import log
from apps.notifications.service import notify_user
from .models import ApprovalStep


def sla_hours(role):
    h = settings.POLICY["SLA_HOURS"]
    return h.get(role, h["default"])


def due_at(step):
    return step.pending_since + timedelta(hours=sla_hours(step.role)) if step.pending_since else None


def sla_state(step, now=None):
    """For display: {"due": iso, "overdue": bool, "escalated": bool} or None if the step is not open."""
    if step.status != ApprovalStep.Status.PENDING or not step.pending_since:
        return None
    now, due = now or timezone.now(), due_at(step)
    return {"due": due, "overdue": now > due, "hours": sla_hours(step.role),
            "reminded": bool(step.reminder_sent_at), "escalated": bool(step.escalated_at)}


def escalation_targets(step):
    """Above-the-approver users to alert: HOD of the lead's department for departmental steps, Principal for
    HOD / Warden / Dean, admins for the Principal."""
    dept = step.application.applicant.class_section.department
    if step.role in ("CLASS_ADVISOR", "SUBJECT_FACULTY", "TECH_COORD", "MENTOR"):
        ra = RoleAssignment.objects.filter(role="HOD", department=dept).select_related("faculty__user")
    elif step.role != "PRINCIPAL":
        ra = RoleAssignment.objects.filter(role="PRINCIPAL").select_related("faculty__user")
    else:
        return list(User.objects.filter(role="ADMIN"))
    return [r.faculty.user for r in ra if r.faculty.user_id != step.approver.user_id]


@transaction.atomic
def run_sla(now=None):
    """Reminder after 1x SLA, escalation after 2x SLA. Each happens once per step. Returns counts."""
    now = now or timezone.now()
    stats = {"checked": 0, "reminded": 0, "escalated": 0}
    steps = (ApprovalStep.objects.select_for_update()
             .filter(status=ApprovalStep.Status.PENDING, pending_since__isnull=False)
             .select_related("application__applicant__class_section__department", "approver__user"))
    for s in steps:
        stats["checked"] += 1
        hours = sla_hours(s.role)
        age = now - s.pending_since
        payload = {"application": s.application_id, "event": s.application.event_name, "step": s.id,
                   "role": s.role, "pending_since": s.pending_since.isoformat(), "sla_hours": hours}
        if age > timedelta(hours=hours) and not s.reminder_sent_at:
            notify_user(s.approver.user, "SLA_REMINDER", payload, ("INAPP", "EMAIL"))
            s.reminder_sent_at = now
            s.save(update_fields=["reminder_sent_at"])
            log(None, "SLA_REMINDER", "ApprovalStep", s.id, {"role": s.role, "hours": hours})
            stats["reminded"] += 1
        if age > timedelta(hours=2 * hours) and not s.escalated_at:
            targets = escalation_targets(s)
            for u in targets:
                notify_user(u, "SLA_ESCALATION", {**payload, "approver": s.approver.name}, ("INAPP", "EMAIL"))
            s.escalated_at = now
            s.save(update_fields=["escalated_at"])
            log(None, "SLA_ESCALATED", "ApprovalStep", s.id,
                {"role": s.role, "approver": s.approver.employee_id, "to": [u.username for u in targets]})
            stats["escalated"] += 1
    return stats
