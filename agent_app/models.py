import os
import uuid

from django.conf import settings
from django.db import models


def document_upload_path(instance, filename):
    # A random folder per upload, so one user cannot guess the URL of
    # another user's PDF (media files are served without a login check).
    return f"documents/{uuid.uuid4().hex}/{os.path.basename(filename)}"


class DocumentModel(models.Model):
    """An uploaded PDF that users can ask questions about."""

    STATUS_PENDING = "pending"
    STATUS_PROCESSING = "processing"
    STATUS_COMPLETED = "completed"
    STATUS_FAILED = "failed"

    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_PROCESSING, "Processing"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_FAILED, "Failed"),
    ]

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="documents",
    )
    title = models.CharField(max_length=255)
    file = models.FileField(upload_to=document_upload_path, max_length=255)
    original_filename = models.CharField(max_length=255, blank=True)
    file_size = models.PositiveBigIntegerField(default=0)
    total_pages = models.PositiveIntegerField(default=0)
    total_chunks = models.PositiveIntegerField(default=0)
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING
    )
    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return self.title


class DocumentChunkModel(models.Model):
    """A piece of a document's text, as stored in the vector store."""

    document = models.ForeignKey(
        DocumentModel, on_delete=models.CASCADE, related_name="chunks"
    )
    content = models.TextField()
    page = models.PositiveIntegerField()
    chunk_index = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["document", "chunk_index"]

    def __str__(self):
        return f"{self.document.title} - page {self.page} (chunk {self.chunk_index})"
