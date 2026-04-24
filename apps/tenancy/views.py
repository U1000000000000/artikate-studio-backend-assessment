from django.http import JsonResponse
from django.views.decorators.http import require_GET

from apps.tenancy.models import Order


@require_GET
def list_tenant_orders(_request):
    orders = list(
        Order.objects.values("id", "tenant_id", "order_number", "amount", "created_at").order_by("id")
    )
    return JsonResponse({"count": len(orders), "orders": orders})
