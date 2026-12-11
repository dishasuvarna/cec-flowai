from django.db import models


class EventApplication(models.Model):
    class Status(models.TextChoices):
        IN_REVIEW = "IN_REVIEW"
        APPROVED = "APPROVED"
        REJECTED = "REJECTED"

    applicant = models.ForeignKey("accounts.StudentProfile", on_delete=models.PROTECT, related_name="applications")
    team_name = models.CharField(max_length=100)
    event_name = models.CharField(max_length=200)
    organizer = models.CharField(max_length=200)
    event_type = models.CharField(max_length=30, default="OTHER")
    mode = models.CharField(max_length=10, default="OFFLINE")
    venue = models.CharField(max_length=200, blank=True)
    start_date = models.DateField()
    end_date = models.DateField()
    description = models.TextField(blank=True)
    financial_support_requested = models.BooleanField(default=False)
    amount_requested = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.IN_REVIEW)
    ai_advisory = models.JSONField(default=dict, blank=True)
    validator_checks = models.JSONField(default=list, blank=True)  # deterministic checks (lead time, hostel, device)
    created_at = models.DateTimeField(auto_now_add=True)


class TeamMember(models.Model):
    application = models.ForeignKey(EventApplication, on_delete=models.CASCADE, related_name="members")
    student = models.ForeignKey("accounts.StudentProfile", on_delete=models.PROTECT)
    is_lead = models.BooleanField(default=False)
    attendance_snapshot = models.JSONField(default=dict)
    eligible = models.BooleanField(default=False)
    ineligible_reasons = models.JSONField(default=list)
    attendance_band = models.CharField(max_length=10, default="CLEAR")  # CLEAR | WARN | ESCALATE | BLOCK
    attendance_flags = models.JSONField(default=list)  # source mismatches, warnings

    class Meta:
        unique_together = ("application", "student")
