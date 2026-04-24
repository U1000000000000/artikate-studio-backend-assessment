import jwt

from django.http import JsonResponse
from django.test import RequestFactory, TestCase

from apps.tenancy.context import get_current_tenant, reset_current_tenant, set_current_tenant
from apps.tenancy.middleware import TenantContextMiddleware
from apps.tenancy.models import Order, Tenant
from django.conf import settings


class TenantIsolationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.tenant_a = Tenant.objects.create(slug="acme", name="Acme")
        cls.tenant_b = Tenant.objects.create(slug="globex", name="Globex")

        token = set_current_tenant(cls.tenant_a)
        try:
            Order.objects.create(tenant=cls.tenant_a, order_number="A-1", amount="100.00")
        finally:
            reset_current_tenant(token)

        token = set_current_tenant(cls.tenant_b)
        try:
            Order.objects.create(tenant=cls.tenant_b, order_number="B-1", amount="250.00")
        finally:
            reset_current_tenant(token)

    def test_objects_all_is_scoped_to_context_tenant(self):
        token = set_current_tenant(self.tenant_a)
        try:
            visible_orders = list(Order.objects.values_list("order_number", flat=True))
        finally:
            reset_current_tenant(token)

        self.assertEqual(visible_orders, ["A-1"])

    def test_cross_tenant_access_fails_under_scoped_manager(self):
        token = set_current_tenant(self.tenant_a)
        try:
            self.assertFalse(Order.objects.filter(order_number="B-1").exists())
            self.assertEqual(Order.objects.count(), 1)
        finally:
            reset_current_tenant(token)

    def test_no_context_returns_empty_queryset(self):
        self.assertEqual(Order.objects.count(), 0)

    def test_create_without_context_raises(self):
        with self.assertRaises(ValueError):
            Order.objects.create(tenant=self.tenant_a, order_number="A-2", amount="10.00")

    def test_create_with_mismatched_tenant_raises(self):
        token = set_current_tenant(self.tenant_a)
        try:
            with self.assertRaises(ValueError):
                Order.objects.create(tenant=self.tenant_b, order_number="BAD-1", amount="10.00")
        finally:
            reset_current_tenant(token)

    def test_middleware_binds_and_cleans_context(self):
        request_factory = RequestFactory()
        request = request_factory.get("/api/tenancy/orders/", HTTP_HOST="acme.example.com")

        observed = {}

        def get_response(_request):
            tenant = get_current_tenant()
            observed["tenant_slug"] = tenant.slug if tenant else None
            return JsonResponse({"ok": True})

        middleware = TenantContextMiddleware(get_response)
        middleware(request)

        self.assertEqual(observed["tenant_slug"], "acme")
        self.assertIsNone(get_current_tenant())

    def test_middleware_resolves_tenant_from_jwt_header(self):
        token = jwt.encode(
            {"tenant_slug": "globex"},
            settings.TENANT_JWT_SECRET,
            algorithm=settings.TENANT_JWT_ALGORITHM,
        )

        request_factory = RequestFactory()
        request = request_factory.get(
            "/api/tenancy/orders/",
            HTTP_HOST="api.example.com",
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )

        observed = {}

        def get_response(_request):
            tenant = get_current_tenant()
            observed["tenant_slug"] = tenant.slug if tenant else None
            return JsonResponse({"ok": True})

        middleware = TenantContextMiddleware(get_response)
        middleware(request)

        self.assertEqual(observed["tenant_slug"], "globex")
        self.assertIsNone(get_current_tenant())
