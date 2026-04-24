from django.http import JsonResponse
from django.views.decorators.http import require_GET

from apps.orders.services import get_orders_summary_broken, get_orders_summary_optimized


@require_GET
def orders_summary_view(request):
    customer_id = request.GET.get("customer_id")
    mode = request.GET.get("mode", "optimized").lower()

    if not customer_id or not customer_id.isdigit():
        return JsonResponse({"error": "customer_id query parameter must be a positive integer."}, status=400)

    summary_fn = get_orders_summary_optimized
    if mode == "broken":
        summary_fn = get_orders_summary_broken

    payload = summary_fn(int(customer_id))
    payload["mode"] = mode
    return JsonResponse(payload)
