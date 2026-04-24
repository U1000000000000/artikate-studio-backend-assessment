import json

from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST

from apps.queueing.models import EmailJob
from apps.queueing.services import create_email_job
from apps.queueing.tasks import send_transactional_email


@require_POST
def enqueue_email_view(request):
    try:
        payload = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON body."}, status=400)

    required = ("to_email", "subject", "body")
    missing_fields = [field for field in required if not payload.get(field)]
    if missing_fields:
        return JsonResponse({"error": f"Missing required fields: {', '.join(missing_fields)}"}, status=400)

    job = create_email_job(
        to_email=payload["to_email"],
        subject=payload["subject"],
        body=payload["body"],
        metadata=payload.get("metadata", {}),
        max_attempts=int(payload.get("max_attempts", 5)),
    )
    send_transactional_email.delay(job.id)

    return JsonResponse({"job_id": job.id, "status": job.status}, status=201)


@require_GET
def get_email_job_view(_request, job_id: int):
    job = EmailJob.objects.filter(pk=job_id).first()
    if job is None:
        return JsonResponse({"error": "Job not found."}, status=404)

    return JsonResponse(
        {
            "job_id": job.id,
            "to_email": job.to_email,
            "status": job.status,
            "attempts": job.attempts,
            "max_attempts": job.max_attempts,
            "last_error": job.last_error,
            "created_at": job.created_at.isoformat(),
            "updated_at": job.updated_at.isoformat(),
            "sent_at": job.sent_at.isoformat() if job.sent_at else None,
        }
    )
