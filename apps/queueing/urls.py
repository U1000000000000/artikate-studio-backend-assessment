from django.urls import path

from apps.queueing.views import enqueue_email_view, get_email_job_view

urlpatterns = [
    path("enqueue/", enqueue_email_view, name="queue-enqueue"),
    path("jobs/<int:job_id>/", get_email_job_view, name="queue-job-status"),
]
