from django.db import models


class AISuggestion(models.Model):
    """Everything AI produces is stored here as advisory data. No agent touches approval state."""
    application = models.ForeignKey("events.EventApplication", on_delete=models.CASCADE)
    agent = models.CharField(max_length=40)
    output = models.JSONField(default=dict)
    citations = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)
