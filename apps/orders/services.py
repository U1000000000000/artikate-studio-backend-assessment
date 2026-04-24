from decimal import Decimal

from django.db.models import Prefetch, QuerySet

from apps.orders.models import Order, OrderLine


def _build_summary_payload(orders: QuerySet[Order]) -> dict:
    grand_total = Decimal("0")
    line_total = Decimal("0")
    line_count = 0

    for order in orders:
        grand_total += order.total_amount
        for line in order.lines.all():
            line_total += line.unit_price * line.quantity
            line_count += 1

    return {
        "order_count": len(orders),
        "line_count": line_count,
        "orders_total": float(grand_total),
        "lines_total": float(line_total),
    }


def get_orders_summary_broken(customer_id: int) -> dict:
    # Intentional N+1: one query for orders, one additional query for each order.lines call.
    orders = list(Order.objects.filter(customer_id=customer_id).order_by("-created_at")[:500])
    return _build_summary_payload(orders)


def get_orders_summary_optimized(customer_id: int) -> dict:
    prefetched_lines = Prefetch(
        "lines",
        queryset=OrderLine.objects.only("order_id", "quantity", "unit_price"),
    )
    orders = list(
        Order.objects.filter(customer_id=customer_id)
        .only("id", "customer_id", "total_amount", "created_at")
        .prefetch_related(prefetched_lines)
        .order_by("-created_at")[:500]
    )
    return _build_summary_payload(orders)
