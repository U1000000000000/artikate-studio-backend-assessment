from django.db import models

from apps.tenancy.managers import TenantManager


class Tenant(models.Model):
    slug = models.SlugField(unique=True)
    name = models.CharField(max_length=120)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return self.slug


class Order(models.Model):
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name="orders")
    order_number = models.CharField(max_length=64)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = TenantManager()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["tenant", "order_number"], name="uq_tenant_order_number"),
        ]

    def __str__(self) -> str:
        return f"{self.tenant.slug}:{self.order_number}"
