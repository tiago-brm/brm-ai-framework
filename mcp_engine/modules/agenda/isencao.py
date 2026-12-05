from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from mcp_engine.core.acoes import ContextoAcao, Previa, TipoAcao
from mcp_engine.core.executor import ExecucaoFalhou
from mcp_engine.modules import ModuleHost
from mcp_engine.modules.agenda.pagamento import formatar_brl
from mcp_engine.modules.agenda.provider import Agendamento
from mcp_engine.modules.agenda.sincronizacao import _normalizar
from mcp_engine.modules.agenda.tempo import FUSO_PADRAO, para_local, parse_dia


class IsentarCobrancaArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paciente: str | None = Field(default=None, min_length=2, max_length=80)
    agendamento_id: str | None = Field(default=None, pattern=r"^[0-9a-fA-F-]{36}$")
    data: str | None = Field(default=None, min_length=10, max_length=10)
    motivo: str = Field(min_length=5, max_length=500)

    @model_validator(mode="after")
    def _referencia(self) -> IsentarCobrancaArgs:
        if (self.paciente is None) == (self.agendamento_id is None):
            raise ValueError("informe paciente ou agendamento_id (um dos dois)")
        return self


def tipo_isentar_cobranca(
    host: ModuleHost, abrir_provider: Callable[[ModuleHost], Any]
) -> TipoAcao:
    def buscar(args: dict[str, Any]) -> Agendamento:
        with abrir_provider(host) as provider:
            if args.get("agendamento_id"):
                agendamento = provider.obter_agendamento(args["agendamento_id"])
                if agendamento is None:
                    raise ExecucaoFalhou("Agendamento não encontrado na Agenda.")
                return agendamento
            alvo = _normalizar(args["paciente"])
            sessoes = [
                a for a in provider.listar_agendamentos() if _normalizar(a.customer_name) == alvo
            ]
            if args.get("data"):
                try:
                    dia = parse_dia(args["data"], datetime.now(FUSO_PADRAO).date())
                except ValueError:
                    raise ExecucaoFalhou("Data inválida (use AAAA-MM-DD).") from None
                sessoes = [
                    a for a in sessoes if para_local(a.inicio_utc, FUSO_PADRAO).date() == dia
                ]
            if not sessoes:
                raise ExecucaoFalhou("Nenhuma sessão desse paciente foi encontrada na Agenda.")
            if len(sessoes) != 1:
                raise ExecucaoFalhou("Há mais de uma sessão; informe a data ou o agendamento_id.")
            return sessoes[0]

    def validar(agendamento: Agendamento) -> None:
        if agendamento.status not in {"NO_SHOW", "CANCELLED"}:
            raise ExecucaoFalhou("Só faltas e cancelamentos tardios podem ter a cobrança isentada.")

    def resumir(args: dict[str, Any]) -> str:
        return f"Isentar a cobrança da sessão de {args.get('paciente') or args['agendamento_id']}"

    def carregar(ctx: ContextoAcao, args: dict[str, Any]) -> Previa:
        agendamento = buscar(args)
        validar(agendamento)
        quando = para_local(agendamento.inicio_utc, FUSO_PADRAO)
        return Previa(
            resumo=f"Isentar cobrança de {agendamento.customer_name} em {quando:%d/%m/%Y às %H:%M}",
            dados={
                "paciente": agendamento.customer_name,
                "data_hora": f"{quando:%d/%m/%Y %H:%M}",
                "andamento": agendamento.status,
                "motivo": args["motivo"],
                "aviso": (
                    "Se já pago, o valor vira crédito do paciente e o psicólogo não recebe repasse."
                ),
            },
        )

    def executar(ctx: ContextoAcao, args: dict[str, Any]) -> dict[str, Any]:
        agendamento = buscar(args)
        validar(agendamento)
        with abrir_provider(host) as provider:
            resposta = provider.isentar_cobranca(
                agendamento.id, args["motivo"], ator=ctx.ator, trace_id=ctx.trace_id
            )
        resumo = "Cobrança isenta na Agenda."
        multa = float(resposta.get("late_fee_waived") or 0)
        if multa > 0:
            resumo += f" Multa por atraso removida: {formatar_brl(round(multa * 100))}."
        return {
            "resumo": resumo,
            "agendamento_id": agendamento.id,
            **resposta,
        }

    return TipoAcao(
        nome="isentar_cobranca",
        titulo="Isentar cobrança de sessão",
        papel_minimo="admin",
        descricao=(
            "Isenta cobrança de falta ou cancelamento tardio. Informe paciente ou agendamento_id,"
            " motivo e, se necessário, data."
        ),
        esquema=IsentarCobrancaArgs,
        resumir=resumir,
        carregar=carregar,
        executar=executar,
    )
