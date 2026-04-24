from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path


def healthcheck(_request):
    return JsonResponse({"status": "ok"})


urlpatterns = [
    path("admin/", admin.site.urls),
    path("health/", healthcheck),
    path("api/orders/", include("apps.orders.urls")),
    path("api/queue/", include("apps.queueing.urls")),
    path("api/tenancy/", include("apps.tenancy.urls")),
    path("silk/", include("silk.urls", namespace="silk")),
]
