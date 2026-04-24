from django.urls import path

from apps.tenancy.views import list_tenant_orders

urlpatterns = [
    path("orders/", list_tenant_orders, name="tenant-orders"),
]
