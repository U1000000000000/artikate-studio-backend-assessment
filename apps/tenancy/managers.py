from django.db import models

from apps.tenancy.context import get_current_tenant


class TenantManager(models.Manager):
    def _current_tenant(self):
        return get_current_tenant()

    def get_queryset(self):
        tenant = self._current_tenant()
        queryset = super().get_queryset()

        if tenant is None:
            return queryset.none()

        return queryset.filter(tenant=tenant)

    def create(self, **kwargs):
        tenant = self._current_tenant()
        if tenant is None:
            raise ValueError("Tenant context is required to create tenant-scoped rows.")

        provided_tenant = kwargs.get("tenant")
        if provided_tenant is not None and provided_tenant != tenant:
            raise ValueError("Provided tenant does not match current tenant context.")

        kwargs["tenant"] = tenant
        return super().create(**kwargs)
