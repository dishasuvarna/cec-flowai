from django.db import models


class ApprovalStep(models.Model):
    class Status(models.TextChoices):
        WAITING = "WAITING"
        PENDING = "PENDING"
        APPROVED = "APPROVED"
        REJECTED = "REJECTED"
        SKIPPED = "SKIPPED"

    application = models.ForeignKey("events.EventApplication", on_delete=models.CASCADE, related_name="steps")
    stage = models.PositiveSmallIntegerField()
    role = models.CharField(max_length=20)
    approver = models.ForeignKey("accounts.FacultyProfile", on_delete=models.PROTECT)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.WAITING)
    remarks = models.TextField(blank=True)
    context = models.CharField(max_length=100, blank=True)  # e.g. subject codes
    is_conditional = models.BooleanField(default=False)
    acted_at = models.DateTimeField(null=True, blank=True)
    pending_since = models.DateTimeField(null=True, blank=True)    # SLA clock starts when the step opens
    reminder_sent_at = models.DateTimeField(null=True, blank=True)
    escalated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["stage", "id"]
