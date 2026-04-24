from celery import shared_task
from celery.exceptions import MaxRetriesExceededError

from apps.queueing.models import EmailJob
from apps.queueing.services import create_email_job, move_job_to_dead_letter, process_email_job


@shared_task(bind=True, max_retries=20, acks_late=True, reject_on_worker_lost=True)
def send_transactional_email(self, job_id: int) -> dict:
    result = process_email_job(job_id)

    if result.status == "retry":
        retry_delay = result.retry_delay_seconds or 1
        try:
            raise self.retry(countdown=retry_delay)
        except MaxRetriesExceededError:
            job = EmailJob.objects.filter(pk=job_id).first()
            if job is not None:
                move_job_to_dead_letter(job, "Celery retries exhausted")
            return {"status": "dead", "job_id": job_id}

    return {"status": result.status, "job_id": job_id}


@shared_task(bind=True)
def enqueue_and_send_email(
    self,
    to_email: str,
    subject: str,
    body: str,
    metadata: dict | None = None,
) -> dict:
    job = create_email_job(to_email=to_email, subject=subject, body=body, metadata=metadata)
    send_transactional_email.delay(job.id)
    return {"job_id": job.id}
