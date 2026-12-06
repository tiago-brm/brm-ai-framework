"""Agendar paciente pelo chat (skill livre, sem Central de Ações).

O chat agenda direto, mas só com paciente, serviço e profissional que existem na Agenda e em horário
futuro. O pedido vai à Agenda com `X-BRM-Actor` e `X-BRM-Trace-Id`; a Agenda trata o mesmo paciente,
serviço, profissional e horário como a mesma sessão, então repetir o pedido nunca duplica. Conflito
de horário e regras de unidade são da Agenda, que recusa com código. A unidade é informada pelo
nome; sem ela, quem atende em mais de uma recebe os nomes para escolher.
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


def _profissional(provider: Any, texto: str) -> Any:
    disponiveis = [p for p in provider.listar_profissionais() if p.disponivel]
    return _um(disponiveis, "nome", "Profissional", texto)


def _unidade(provider: Any, profissional: Any, pedida: str) -> tuple[Any, list[Any]]:
    """Devolve a unidade escolhida (ou None) e todas as unidades ativas."""
    todas = provider.listar_unidades()
    ids = provider.unidades_por_staff().get(profissional.id, set())
    dele = [u for u in todas if u.id in ids]
    opcoes = dele or todas
    nomes = ", ".join(sorted(u.nome for u in opcoes))
    if not pedida:
        if len(dele) > 1:
            raise ExecucaoFalhou(f"{profissional.nome} atende em mais de uma unidade: {nomes}.")
        return (dele[0] if dele else None), todas
    alvo = _normalizar(pedida)
    exatas = [u for u in opcoes if _normalizar(u.nome) == alvo]
    achadas = exatas or [u for u in opcoes if alvo and alvo in _normalizar(u.nome)]
    if len(achadas) != 1:
        problema = "ambígua" if achadas else "não encontrada"
        escolha = f" Escolha entre: {nomes}." if nomes else ""
        raise ExecucaoFalhou(f"Unidade {problema} para {profissional.nome}: {pedida!r}.{escolha}")
    return achadas[0], todas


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
        pedida = _texto(args, "unidade", obrigatorio=False)
        nota = _texto(args, "observacao", obrigatorio=False, maximo=500)
        with abrir_provider(host) as provider:
            cliente = _um(provider.buscar_clientes(paciente, 20, 0), "nome", "Paciente", paciente)
            serv = _um(
                [s for s in provider.listar_servicos() if s.disponivel], "nome", "Serviço", servico
            )
            prof = _profissional(provider, profissional)
            unidade, unidades = _unidade(provider, prof, pedida)
            chave = hashlib.sha256(
                f"{cliente.id}|{serv.id}|{prof.id}|{inicio.isoformat()}".encode()
            ).hexdigest()
            resposta = provider.criar_agendamento(
                customer_id=cliente.id,
                service_id=serv.id,
                staff_id=prof.id,
                inicio=inicio,
                unidade_id=unidade.id if unidade else None,
                nota=nota or None,
                chave=f"brm-agendar-{chave[:32]}",
                ator=ctx.actor,
                trace_id=ctx.trace_id,
            )
        quando = para_local(inicio, FUSO_PADRAO).strftime("%d/%m/%Y às %H:%M")
        repetido = bool(resposta.get("duplicate"))
        situacao = "Já estava agendado" if repetido else "Agendado"
        gravada = next((u for u in unidades if u.id == resposta.get("location_id")), None)
        local = gravada or (None if repetido else unidade)
        onde = f", unidade {local.nome}" if local else ""
        return {
            "agendado": True,
            "ja_estava_agendado": repetido,
            "agendamento_id": resposta.get("id") or resposta.get("appointment_id"),
            "status": resposta.get("status"),
            "paciente": cliente.nome,
            "servico": serv.nome,
            "profissional": prof.nome,
            "unidade": local.nome if local else None,
            "quando": quando,
            "resumo": f"{situacao}: {cliente.nome}, {serv.nome} com {prof.nome}, {quando}{onde}.",
        }

    def previa(args: dict[str, Any]) -> str:
        profissional = _texto(args, "profissional")
        with abrir_provider(host) as provider:
            prof = _profissional(provider, profissional)
            unidade, _ = _unidade(provider, prof, _texto(args, "unidade", obrigatorio=False))
        return f"Unidade: {unidade.nome}" if unidade else ""

    agendar.previa = previa  # type: ignore[attr-defined]
    return agendar
