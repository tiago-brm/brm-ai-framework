from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from mcp_engine.core.executor import ExecucaoFalhou
from mcp_engine.modules import BaseModule, ModuleHost
from mcp_engine.modules.portal.handlers import criar_handlers
from mcp_engine.modules.portal.provider import (
    HttpPortalProvider,
    PortalConfigInvalida,
    PortalProvider,
)


def provider_http(host: ModuleHost) -> HttpPortalProvider:
    try:
        token = host.secrets.get("portal_admin_token")
        base_url = host.secrets.get("portal_base_url")
    except ExecucaoFalhou:
        raise PortalConfigInvalida(
            "O portal não está configurado neste cliente (faltam os segredos"
            " portal_admin_token e portal_base_url)."
        ) from None
    return HttpPortalProvider(base_url, token)


class PortalModule(BaseModule):
    provider_factory: Callable[[ModuleHost], PortalProvider] | None = None

    @contextmanager
    def abrir_provider(self, host: ModuleHost) -> Iterator[PortalProvider]:
        provider = self.provider_factory(host) if self.provider_factory else provider_http(host)
        try:
            yield provider
        finally:
            fechar = getattr(provider, "fechar", None)
            if fechar:
                fechar()

    def install(self, host: ModuleHost) -> None:
        for nome, handler in criar_handlers(host, lambda: self.abrir_provider(host)).items():
            host.handlers.register(nome, handler)


MODULE = PortalModule(Path(__file__).parent)
