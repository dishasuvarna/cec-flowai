from django.db import models


class PolicyDocument(models.Model):
    title = models.CharField(max_length=200)
    version = models.CharField(max_length=20, blank=True)
    source_ref = models.CharField(max_length=100)  # e.g. HST-01
    is_active = models.BooleanField(default=True)


class PolicyChunk(models.Model):
    document = models.ForeignKey(PolicyDocument, on_delete=models.CASCADE, related_name="chunks")
    section_ref = models.CharField(max_length=60)
    text = models.TextField()
    # TODO(semantic RAG): add pgvector VectorField(dimensions=384) + migration enabling the extension
