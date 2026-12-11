import hashlib, json

from django.db import transaction


def _digest(prev, actor, action, entity, entity_id, data):
    payload = json.dumps([prev, actor, action, entity, str(entity_id), data], sort_keys=True, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()


@transaction.atomic
def log(user, action, entity, entity_id, data=None):
    from .models import AuditLog
    data = data or {}
    actor = user.username if user else "SYSTEM"
    last = AuditLog.objects.select_for_update().order_by("-id").first()
    prev = last.hash if last else ""
    return AuditLog.objects.create(actor=actor, action=action, entity=entity, entity_id=str(entity_id),
                                   data=json.loads(json.dumps(data, default=str)), prev_hash=prev,
                                   hash=_digest(prev, actor, action, entity, entity_id, data))


def verify_chain():
    from .models import AuditLog
    prev = ""
    for r in AuditLog.objects.order_by("id"):
        if r.prev_hash != prev or r.hash != _digest(prev, r.actor, r.action, r.entity, r.entity_id, r.data):
            return False, r.id
        prev = r.hash
    return True, None
