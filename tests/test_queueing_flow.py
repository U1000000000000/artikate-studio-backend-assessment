from collections import deque

from django.test import TestCase, override_settings
import fakeredis

from apps.queueing.models import DeadLetterEmail, EmailJob, EmailJobStatus
from apps.queueing.services import EmailProviderError, create_email_job, process_email_job


@override_settings(
    EMAIL_RATE_LIMIT_PER_MINUTE=200,
    EMAIL_RATE_LIMIT_WINDOW_SECONDS=60,
)
class QueueingFlowTests(TestCase):
    def test_bulk_jobs_respect_rate_limit_and_retry(self):
        redis_client = fakeredis.FakeRedis(decode_responses=True)
        send_timestamps: list[int] = []
        fail_once_ids: set[int] = set()

        def provider(job, now_ms):
            send_timestamps.append(now_ms)
            if job.metadata.get("force_fail_once") and job.id not in fail_once_ids:
                fail_once_ids.add(job.id)
                raise EmailProviderError("Intentional transient failure")

        job_ids = []
        for idx in range(500):
            metadata = {}
            if idx == 123:
                metadata["force_fail_once"] = True
            job = create_email_job(
                to_email=f"user{idx}@example.com",
                subject=f"Order confirmation #{idx}",
                body="Thanks for your purchase",
                metadata=metadata,
                max_attempts=5,
            )
            job_ids.append(job.id)

        pending = deque(job_ids)
        now_ms = 1_000_000
        retries_seen = 0
        safety_counter = 0

        while pending and safety_counter < 100_000:
            safety_counter += 1
            job_id = pending.popleft()
            result = process_email_job(
                job_id=job_id,
                redis_client=redis_client,
                provider_fn=provider,
                now_ms=now_ms,
            )

            if result.status == "retry":
                retries_seen += 1
                pending.append(job_id)

            now_ms += 100

        self.assertEqual(len(pending), 0, "Queue did not drain in the simulation window.")
        self.assertGreater(retries_seen, 0, "Expected at least one retry event.")
        self.assertEqual(EmailJob.objects.count(), 500)
        self.assertEqual(EmailJob.objects.filter(status=EmailJobStatus.SENT).count(), 500)
        self.assertEqual(EmailJob.objects.filter(status=EmailJobStatus.DEAD).count(), 0)

        retried_job = EmailJob.objects.get(to_email="user123@example.com")
        self.assertGreaterEqual(retried_job.attempts, 2)

        for ts in send_timestamps:
            sent_in_last_minute = sum(1 for value in send_timestamps if ts - 60_000 < value <= ts)
            self.assertLessEqual(sent_in_last_minute, 200)

    def test_permanent_failures_end_in_dead_letter(self):
        redis_client = fakeredis.FakeRedis(decode_responses=True)

        job = create_email_job(
            to_email="failed@example.com",
            subject="Will fail permanently",
            body="payload",
            metadata={"force_permanent_failure": True},
            max_attempts=2,
        )

        now_ms = 5_000_000
        for _ in range(3):
            result = process_email_job(job.id, redis_client=redis_client, now_ms=now_ms)
            now_ms += 1_000
            if result.status == "dead":
                break

        job.refresh_from_db()
        self.assertEqual(job.status, EmailJobStatus.DEAD)
        self.assertEqual(DeadLetterEmail.objects.count(), 1)
        self.assertIn("permanent provider failure", job.last_error.lower())
