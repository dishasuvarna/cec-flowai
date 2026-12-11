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
