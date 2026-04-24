from dataclasses import dataclass
from typing import Callable

from django.conf import settings
from django.utils import timezone
import redis

from apps.queueing.models import DeadLetterEmail, EmailJob, EmailJobStatus
from apps.queueing.rate_limiter import RedisSlidingWindowRateLimiter


class EmailProviderError(Exception):
    pass


@dataclass(frozen=True)
class ProcessResult:
    status: str
    retry_delay_seconds: int | None = None
    reason: str | None = None


def get_redis_client(redis_client=None):
    if redis_client is not None:
        return redis_client
    return redis.Redis.from_url(settings.REDIS_URL, decode_responses=True)


def default_email_provider_send(job: EmailJob, _now_ms: int | None = None) -> None:
    # Deterministic hooks for tests and demo scenarios.
    if job.metadata.get("force_permanent_failure"):
        raise EmailProviderError("Simulated permanent provider failure")

    if job.metadata.get("force_fail_once") and not job.metadata.get("failed_once"):
        metadata = dict(job.metadata)
        metadata["failed_once"] = True
        job.metadata = metadata
        job.save(update_fields=["metadata", "updated_at"])
        raise EmailProviderError("Simulated transient provider failure")


def exponential_backoff_seconds(attempt_number: int) -> int:
    return min(2 ** max(attempt_number - 1, 0), 60)


def move_job_to_dead_letter(job: EmailJob, reason: str) -> None:
    DeadLetterEmail.objects.create(
        email_job=job,
        payload={
            "to_email": job.to_email,
            "subject": job.subject,
            "body": job.body,
            "metadata": job.metadata,
            "attempts": job.attempts,
        },
        reason=reason,
    )
    job.status = EmailJobStatus.DEAD
    job.last_error = reason
    job.save(update_fields=["status", "last_error", "updated_at"])


def process_email_job(
    job_id: int,
    redis_client=None,
    provider_fn: Callable[[EmailJob, int | None], None] = default_email_provider_send,
    now_ms: int | None = None,
) -> ProcessResult:
    try:
        job = EmailJob.objects.get(pk=job_id)
    except EmailJob.DoesNotExist:
        return ProcessResult(status="noop", reason="job_not_found")

    if job.status in (EmailJobStatus.SENT, EmailJobStatus.DEAD):
        return ProcessResult(status="noop", reason="job_finished")

    limiter = RedisSlidingWindowRateLimiter(
        redis_client=get_redis_client(redis_client),
        key_prefix="rate-limit:emails",
        limit_per_window=settings.EMAIL_RATE_LIMIT_PER_MINUTE,
        window_seconds=settings.EMAIL_RATE_LIMIT_WINDOW_SECONDS,
        fail_open=settings.RATE_LIMIT_FAIL_OPEN,
    )

    decision = limiter.allow(bucket="transactional", now_ms=now_ms)
    if not decision.allowed:
        return ProcessResult(status="retry", retry_delay_seconds=1, reason="rate_limited")

    job.status = EmailJobStatus.PROCESSING
    job.attempts += 1
    job.save(update_fields=["status", "attempts", "updated_at"])

    try:
        provider_fn(job, now_ms)
    except EmailProviderError as exc:
        message = str(exc)
        if job.attempts < job.max_attempts:
            job.status = EmailJobStatus.QUEUED
            job.last_error = message
            job.save(update_fields=["status", "last_error", "updated_at"])
            return ProcessResult(
                status="retry",
                retry_delay_seconds=exponential_backoff_seconds(job.attempts),
                reason=message,
            )

        move_job_to_dead_letter(job, message)
        return ProcessResult(status="dead", reason=message)
    except Exception as exc:  # pragma: no cover - defensive fallback.
        message = f"Unexpected worker error: {exc}"
        move_job_to_dead_letter(job, message)
        return ProcessResult(status="dead", reason=message)

    job.status = EmailJobStatus.SENT
    job.last_error = ""
    job.sent_at = timezone.now()
    job.save(update_fields=["status", "last_error", "sent_at", "updated_at"])
    return ProcessResult(status="sent")


def create_email_job(
    to_email: str,
    subject: str,
    body: str,
    metadata: dict | None = None,
    max_attempts: int = 5,
) -> EmailJob:
    return EmailJob.objects.create(
        to_email=to_email,
        subject=subject,
        body=body,
        metadata=metadata or {},
        max_attempts=max_attempts,
    )
