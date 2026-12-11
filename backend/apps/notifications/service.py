def notify_parents(app, event):
    """Stub: queues Notification rows. Plug an email/SMS gateway in a worker later."""
    from .models import Notification
    count = 0
    for m in app.members.select_related("student__user"):
        s = m.student
        payload = {"event": app.event_name, "student": s.name, "usn": s.usn, "application": app.id}
        Notification.objects.create(recipient_user=s.user, channel="INAPP", template=event, payload=payload)
        count += 1
        for ch, contact in (("EMAIL", s.parent_email), ("SMS", s.parent_phone)):
            if contact:
                Notification.objects.create(parent_contact=contact, channel=ch, template=f"PARENT_{event}", payload=payload)
                count += 1
    return count


def notify_user(user, template, payload, channels=("INAPP",)):
    """Queue a notification for a staff user (in-app; EMAIL also queued when the user has an address)."""
    from .models import Notification
    n = 0
    for ch in channels:
        if ch == "EMAIL" and not user.email:
            continue
        Notification.objects.create(recipient_user=user, channel=ch, template=template, payload=payload)
        n += 1
    return n


def notify_od_staff(app):
    """HST-01 feature 37: after approval, tell every subject instructor exactly which periods the team will miss,
    and tell the class advisors and mentors that the OD was granted."""
    from apps.academics.missed import missed_classes, periods_by_faculty
    from apps.accounts.models import FacultyProfile
    missed = missed_classes(app)
    per_fac = periods_by_faculty(missed)
    count = 0
    base = {"application": app.id, "event": app.event_name, "start_date": str(app.start_date),
            "end_date": str(app.end_date)}
    for f in FacultyProfile.objects.filter(id__in=per_fac).select_related("user"):
        count += notify_user(f.user, "OD_MISSED_CLASS_NOTICE", {**base, "periods": per_fac[f.id]}, ("INAPP", "EMAIL"))
    usns = sorted(app.members.values_list("student__usn", flat=True))
    for s in app.steps.filter(role__in=["CLASS_ADVISOR", "MENTOR"]).select_related("approver__user"):
        count += notify_user(s.approver.user, "OD_GRANTED_NOTICE",
                             {**base, "usns": usns, "as": s.role, "periods_missed": missed["total_periods"]})
    return count
