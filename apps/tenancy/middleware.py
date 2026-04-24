import jwt
from jwt import PyJWTError

from django.conf import settings

from apps.tenancy.context import reset_current_tenant, set_current_tenant
from apps.tenancy.models import Tenant


class TenantContextMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        tenant = self._resolve_tenant(request)
        request.tenant = tenant
        token = set_current_tenant(tenant)

        try:
            return self.get_response(request)
        finally:
            reset_current_tenant(token)

    def _resolve_tenant(self, request):
        tenant_slug = request.headers.get("X-Tenant-Slug")
        if tenant_slug:
            return Tenant.objects.filter(slug=tenant_slug).first()

        tenant_slug = self._tenant_slug_from_jwt(request)
        if tenant_slug:
            return Tenant.objects.filter(slug=tenant_slug).first()

        host = request.get_host().split(":")[0]
        host_parts = host.split(".")
        if len(host_parts) >= 3:
            return Tenant.objects.filter(slug=host_parts[0]).first()

        return None

    def _tenant_slug_from_jwt(self, request):
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return None

        token = auth_header[7:].strip()
        if not token:
            return None

        try:
            payload = jwt.decode(
                token,
                settings.TENANT_JWT_SECRET,
                algorithms=[settings.TENANT_JWT_ALGORITHM],
            )
        except PyJWTError:
            return None

        slug = payload.get("tenant_slug")
        if not isinstance(slug, str):
            return None
        return slug
