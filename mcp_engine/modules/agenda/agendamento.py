"""Agendar paciente pelo chat (skill livre, sem Central de Ações).

O chat agenda direto, mas só com paciente, serviço e profissional que existem na Agenda e em horário
futuro. O pedido vai à Agenda com `X-BRM-Actor` e `X-BRM-Trace-Id`; a Agenda trata o mesmo paciente,
serviço, profissional e horário como a mesma sessão, então repetir o pedido nunca duplica. Conflito
de horário e regras de unidade são da Agenda, que recusa com código.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from datetime import datetime
from typing import Any

from mcp_engine.core.executor import ExecucaoFalhou, Handler, HandlerContext
from mcp_engine.modules import ModuleHost
from mcp_engine.modules.agenda.sincronizacao import _normalizar
from mcp_engine.modules.agenda.tempo import FUSO_PADRAO, para_local

_UUID = re.compile(r"^[0-9a-fA-F-]{36}$")
_HORA = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _um(itens: list[Any], nome: str, rotulo: str, texto: str) -> Any:
    alvo = _normalizar(texto)
    exatos = [i for i in itens if _normalizar(getattr(i, nome)) == alvo]
    achados = exatos or [i for i in itens if alvo in _normalizar(getattr(i, nome))]
    if not achados:
        raise ExecucaoFalhou(f"{rotulo} não encontrado na Agenda: {texto!r}.")
    if len({i.id for i in achados}) > 1:
        raise ExecucaoFalhou(
            f"Mais de um {rotulo.lower()} corresponde a esse nome; informe o nome completo."
        )
    return achados[0]


def _inicio(data: str, hora: str) -> datetime:
    if not _HORA.match(hora):
        raise ExecucaoFalhou("Hora inválida (use HH:MM, por exemplo 14:30).")
    try:
        dia = datetime.strptime(data, "%Y-%m-%d").date()
    except ValueError:
        raise ExecucaoFalhou("Data inválida (use AAAA-MM-DD).") from None
    h, m = (int(x) for x in hora.split(":"))
    inicio = datetime(dia.year, dia.month, dia.day, h, m, tzinfo=FUSO_PADRAO)
    if inicio <= datetime.now(FUSO_PADRAO):
        raise ExecucaoFalhou("O horário precisa ser futuro.")
    return inicio


def _texto(args: dict[str, Any], chave: str, *, obrigatorio: bool = True, maximo: int = 80) -> str:
    valor = args.get(chave)
    if valor is None or str(valor).strip() == "":
        if obrigatorio:
            raise ExecucaoFalhou(f"Informe {chave}.")
        return ""
    texto = str(valor).strip()
    if len(texto) > maximo:
        raise ExecucaoFalhou(f"{chave} excede {maximo} caracteres.")
    return texto


def handler_agendar_paciente(
    host: ModuleHost, abrir_provider: Callable[[ModuleHost], Any]
) -> Handler:
    def agendar(ctx: HandlerContext, args: dict[str, Any]) -> dict[str, Any]:
        paciente = _texto(args, "paciente")
        servico = _texto(args, "servico")
        profissional = _texto(args, "profissional")
        inicio = _inicio(_texto(args, "data", maximo=10), _texto(args, "hora", maximo=5))
        unidade_id = _texto(args, "unidade_id", obrigatorio=False, maximo=36)
        if unidade_id and not _UUID.match(unidade_id):
            raise ExecucaoFalhou("unidade_id inválido (use o identificador da unidade na Agenda).")
        nota = _texto(args, "observacao", obrigatorio=False, maximo=500)
        with abrir_provider(host) as provider:
            cliente = _um(provider.buscar_clientes(paciente, 20, 0), "nome", "Paciente", paciente)
            serv = _um(
                [s for s in provider.listar_servicos() if s.disponivel], "nome", "Serviço", servico
            )
            prof = _um(
                [p for p in provider.listar_profissionais() if p.disponivel],
                "nome",
                "Profissional",
                profissional,
            )
            chave = hashlib.sha256(
                f"{cliente.id}|{serv.id}|{prof.id}|{inicio.isoformat()}".encode()
            ).hexdigest()
            resposta = provider.criar_agendamento(
                customer_id=cliente.id,
                service_id=serv.id,
                staff_id=prof.id,
                inicio=inicio,
                unidade_id=unidade_id or None,
                nota=nota or None,
                chave=f"brm-agendar-{chave[:32]}",
                ator=ctx.actor,
                trace_id=ctx.trace_id,
            )
        quando = para_local(inicio, FUSO_PADRAO).strftime("%d/%m/%Y às %H:%M")
        repetido = bool(resposta.get("duplicate"))
        situacao = "Já estava agendado" if repetido else "Agendado"
        return {
            "agendado": True,
            "ja_estava_agendado": repetido,
            "agendamento_id": resposta.get("id") or resposta.get("appointment_id"),
            "status": resposta.get("status"),
            "paciente": cliente.nome,
            "servico": serv.nome,
            "profissional": prof.nome,
            "quando": quando,
            "resumo": f"{situacao}: {cliente.nome}, {serv.nome} com {prof.nome}, {quando}.",
        }

    return agendar
