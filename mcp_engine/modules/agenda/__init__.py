"""Módulo `agenda`: leitura e sincronização da Agenda (spec 026) e contrato de sessão pela
Central de Ações (spec 035)."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path

from mcp_engine.core.executor import ExecucaoFalhou
from mcp_engine.modules import BaseModule, ConexaoEditavel, ModuleError, ModuleHost
from mcp_engine.modules.agenda.agendamento import handler_agendar_paciente
from mcp_engine.modules.agenda.aviso_gestor import AvisoGestor
from mcp_engine.modules.agenda.bonus import (
    tipo_consultar_bonus,
    tipo_definir_aptidao_bonus,
    tipo_definir_corte_bonus,
)
from mcp_engine.modules.agenda.comprovante import tipo_registrar_comprovante
from mcp_engine.modules.agenda.contrato import (
    FATOS_CONTRATO,
    fatos_contrato,
    handler_contratos_pendentes,
    tipo_emitir_contrato,
)
from mcp_engine.modules.agenda.crp import tipo_definir_crp
from mcp_engine.modules.agenda.handlers import criar_handlers
from mcp_engine.modules.agenda.homologacao import tipo_excluir_homologacao
from mcp_engine.modules.agenda.isencao import tipo_isentar_cobranca
from mcp_engine.modules.agenda.pagamento import tipo_confirmar_pagamento, tipo_registrar_pagamento
from mcp_engine.modules.agenda.provider import (
    AgendaConfigInvalida,
    AgendaProvider,
    HttpAgendaCadastroProvider,
)
from mcp_engine.modules.agenda.recibo import tipo_emitir_recibo
from mcp_engine.modules.agenda.sincronizacao import executar_sincronizacao
from mcp_engine.modules.agenda.status_sessao import tipo_atualizar_status
from mcp_engine.modules.agenda.tempo import FUSO_PADRAO

__all__ = ["MODULE", "AgendaModule", "executar_sincronizacao"]


def provider_http(host: ModuleHost, dominios: tuple[str, ...]) -> HttpAgendaCadastroProvider:
    link = host.url_publica("/#/conexoes") if host.url_publica else "a tela Conexões"
    try:
        chave = host.secrets.get("agenda_api_key")
        url = host.secrets.get("agenda_base_url")
        return HttpAgendaCadastroProvider(url, chave, dominios=dominios)
    except ExecucaoFalhou:
        raise AgendaConfigInvalida(
            f"A Agenda não está configurada. Abra Conexões: {link}."
        ) from None


class AgendaModule(BaseModule):
    provider_factory: Callable[[ModuleHost], AgendaProvider] | None = None

    def conexoes_editaveis(self) -> tuple[ConexaoEditavel, ...]:
        return (
            ConexaoEditavel(
                "agenda_base_url", "Endereço da Agenda", "url", "admin", "URL base da Agenda.",
            ),
            ConexaoEditavel(
                "agenda_api_key", "Chave da Agenda", "secret", "admin", "Chave de integração.",
            ),
            ConexaoEditavel(
                "agenda_purge_signing_key",
                "Chave de assinatura da exclusão de homologação",
                "secret",
                "super_admin",
                "A chave pública correspondente é cadastrada na página Homologação da Agenda.",
            ),
            ConexaoEditavel(
                "avisos_email_destinatarios", "E-mails para avisos", "email_list", "admin",
                "Separe os e-mails por vírgula.",
            ),
            ConexaoEditavel(
                "openrouter_api_key", "Chave OpenRouter", "secret", "super_admin",
                "Credencial BRM usada na manutenção.",
            ),
        )

    @contextmanager
    def abrir_provider(self, host: ModuleHost) -> Iterator[AgendaProvider]:
        provider = (
            self.provider_factory(host)
            if self.provider_factory
            else provider_http(host, self.manifest.dominios_requeridos)
        )
        try:
            yield provider
        finally:
            fechar = getattr(provider, "fechar", None)
            if fechar:
                fechar()

    def install(self, host: ModuleHost) -> None:
        if "financeiro" not in host.modulos:
            raise ModuleError("o módulo 'agenda' exige o módulo 'financeiro' habilitado")

        def hoje() -> date:
            return datetime.now(FUSO_PADRAO).date()

        for nome, handler in criar_handlers(host, self.abrir_provider, hoje).items():
            host.handlers.register(nome, handler)
        host.handlers.register(
            "contratos_pendentes", handler_contratos_pendentes(host, self.abrir_provider, hoje)
        )
        host.handlers.register(
            "agendar_paciente", handler_agendar_paciente(host, self.abrir_provider)
        )
        host.registrar_provedor_fatos(
            "contrato", fatos_contrato(host, self.abrir_provider), FATOS_CONTRATO
        )
        host.registrar_tipo_acao(tipo_emitir_contrato(host, self.abrir_provider))
        host.registrar_tipo_acao(tipo_atualizar_status(host, self.abrir_provider))
        host.registrar_tipo_acao(tipo_registrar_pagamento(host, self.abrir_provider))
        aviso = AvisoGestor(host)
        host.registrar_rotina("resumo_pagamentos", aviso.resumo_diario)
        host.registrar_tipo_acao(tipo_registrar_comprovante(host, self.abrir_provider, aviso))
        host.registrar_tipo_acao(tipo_confirmar_pagamento(host, self.abrir_provider))
        host.registrar_tipo_acao(tipo_isentar_cobranca(host, self.abrir_provider))
        host.registrar_tipo_acao(tipo_emitir_recibo(host, self.abrir_provider))
        host.registrar_tipo_acao(tipo_definir_crp(host, self.abrir_provider))
        host.registrar_tipo_acao(tipo_consultar_bonus(host, self.abrir_provider))
        host.registrar_tipo_acao(tipo_definir_corte_bonus(host, self.abrir_provider))
        host.registrar_tipo_acao(tipo_definir_aptidao_bonus(host, self.abrir_provider))
        host.registrar_tipo_acao(tipo_excluir_homologacao(host, self.abrir_provider))
        host.module_api("financeiro").ao_faltar_paciente(lambda: executar_sincronizacao(host))


MODULE = AgendaModule(Path(__file__).parent)
