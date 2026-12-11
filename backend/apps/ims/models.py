from django.db import models


class MockAttendance(models.Model):
    """Mock data only. Replaced by the real IMS once authorised API access exists."""
    usn = models.CharField(max_length=20, db_index=True)
    subject_code = models.CharField(max_length=15)
    held = models.PositiveIntegerField()
    attended = models.PositiveIntegerField()
