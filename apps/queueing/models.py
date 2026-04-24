from django.db import models
from django.utils import timezone


class EmailJobStatus(models.TextChoices):
    QUEUED = "queued", "Queued"
    PROCESSING = "processing", "Processing"
    SENT = "sent", "Sent"
    DEAD = "dead", "Dead"


class EmailJob(models.Model):
    to_email = models.EmailField()
    subject = models.CharField(max_length=255)
    body = models.TextField()
    metadata = models.JSONField(default=dict, blank=True)

    status = models.CharField(max_length=16, choices=EmailJobStatus.choices, default=EmailJobStatus.QUEUED)
    attempts = models.PositiveIntegerField(default=0)
    max_attempts = models.PositiveIntegerField(default=5)
    last_error = models.TextField(blank=True)

    scheduled_for = models.DateTimeField(default=timezone.now, db_index=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["status", "scheduled_for"]),
            models.Index(fields=["created_at"]),
        ]

    def __str__(self) -> str:
        return f"EmailJob<{self.id}:{self.to_email}:{self.status}>"


class DeadLetterEmail(models.Model):
    email_job = models.ForeignKey(EmailJob, on_delete=models.SET_NULL, null=True, blank=True, related_name="dead_letters")
    payload = models.JSONField(default=dict)
    reason = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"DeadLetter<{self.id}>"
