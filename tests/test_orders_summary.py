from decimal import Decimal

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.orders.models import Customer, Order, OrderLine
from apps.orders.services import get_orders_summary_broken, get_orders_summary_optimized


class OrdersSummaryQueryCountTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = Customer.objects.create(email="mobile@example.com", name="Mobile User")

        for idx in range(60):
            order = Order.objects.create(
                customer=cls.customer,
                external_id=f"ORD-{idx:04d}",
                total_amount=Decimal("120.00"),
            )
            for line_idx in range(4):
                OrderLine.objects.create(
                    order=order,
                    product_name=f"Item-{line_idx}",
                    quantity=2,
                    unit_price=Decimal("15.00"),
                )

    def test_optimized_summary_has_significantly_fewer_queries(self):
        with CaptureQueriesContext(connection) as broken_context:
            broken_payload = get_orders_summary_broken(self.customer.id)

        with CaptureQueriesContext(connection) as optimized_context:
            optimized_payload = get_orders_summary_optimized(self.customer.id)

        self.assertEqual(broken_payload["order_count"], optimized_payload["order_count"])
        self.assertEqual(broken_payload["lines_total"], optimized_payload["lines_total"])
        self.assertGreater(len(broken_context), len(optimized_context))
        self.assertGreaterEqual(len(broken_context) - len(optimized_context), 40)
