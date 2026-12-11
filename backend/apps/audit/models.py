from django.db import models


class AuditLog(models.Model):
    actor = models.CharField(max_length=60, default="SYSTEM")
    action = models.CharField(max_length=60)
    entity = models.CharField(max_length=60)
    entity_id = models.CharField(max_length=30)
    data = models.JSONField(default=dict)
    ts = models.DateTimeField(auto_now_add=True)
    prev_hash = models.CharField(max_length=64, blank=True)
    hash = models.CharField(max_length=64)

    def save(self, *a, **k):
        if self.pk:
            raise PermissionError("AuditLog is append-only")
        super().save(*a, **k)

    def delete(self, *a, **k):
        raise PermissionError("AuditLog is append-only")
