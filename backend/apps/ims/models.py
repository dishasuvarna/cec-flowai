from django.db import models


class MockAttendance(models.Model):
    """Mock data only. Replaced by the real IMS once authorised API access exists."""
    usn = models.CharField(max_length=20, db_index=True)
    subject_code = models.CharField(max_length=15)
    held = models.PositiveIntegerField()
    attended = models.PositiveIntegerField()


class AttendanceSnapshot(models.Model):
    """One dated per-subject attendance figure from one source (live dashboard, Form 11C, ...).
    Sources can disagree, so nothing is overwritten: every snapshot is kept and mismatches are flagged."""
    SOURCES = [("DASHBOARD", "IMS attendance dashboard"), ("FORM_11C", "Form 11C shortage report")]
    usn = models.CharField(max_length=20, db_index=True)
    subject_code = models.CharField(max_length=15)
    percent = models.DecimalField(max_digits=5, decimal_places=2)
    source = models.CharField(max_length=12, choices=SOURCES)
    as_of = models.DateField()
    note = models.CharField(max_length=120, blank=True)

    class Meta:
        unique_together = ("usn", "subject_code", "source", "as_of")
