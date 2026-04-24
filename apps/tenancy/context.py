from contextvars import ContextVar, Token


_current_tenant: ContextVar = ContextVar("current_tenant", default=None)


def set_current_tenant(tenant) -> Token:
    return _current_tenant.set(tenant)


def reset_current_tenant(token: Token) -> None:
    _current_tenant.reset(token)


def get_current_tenant():
    return _current_tenant.get()
