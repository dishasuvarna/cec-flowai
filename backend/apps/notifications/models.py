from django.db import models


class Notification(models.Model):
    recipient_user = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.CASCADE)
    parent_contact = models.CharField(max_length=120, blank=True)
    channel = models.CharField(max_length=10)  # INAPP | EMAIL | SMS
    template = models.CharField(max_length=40)
    payload = models.JSONField(default=dict)
    status = models.CharField(max_length=10, default="QUEUED")  # swap stub for real gateway
    created_at = models.DateTimeField(auto_now_add=True)
