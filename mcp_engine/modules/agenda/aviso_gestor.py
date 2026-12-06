"""E-mail ao gestor (spec 039): um aviso por comprovante lido e o resumo diário dos lançamentos.

Só saem iniciais, valor, forma, quem lançou e o resultado. Destinatários vêm do cofre do cliente.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from mcp_engine.core import email_sender
from mcp_engine.core.executor import ExecucaoFalhou, SecretNotFound
from mcp_engine.core.models import ComprovantesPagamentoConfig
from mcp_engine.core.state import ControleRow, StateStore
from mcp_engine.modules import ModuleHost
from mcp_engine.modules.agenda.pagamento import (
    ROTULOS,
    SEM_NOME,
    _centavos,
    _forma,
    formatar_brl,
)

logger = logging.getLogger(__name__)

_CHAVE_RESUMO = "resumo_pagamentos_enviado_em"
_PARTICULAS = {"da", "das", "de", "do", "dos", "e"}
_fila = ThreadPoolExecutor(max_workers=1, thread_name_prefix="aviso-email")


def _agora() -> datetime:
    return datetime.now(UTC)


def iniciais(nome: str | None) -> str:
    if not nome or nome == SEM_NOME:
        return "não informado"
    palavras = [p for p in nome.split() if p[0].isalpha() and p.lower() not in _PARTICULAS]
    if not palavras:
        return "não informado"
    escolhidas = [palavras[0], palavras[-1]] if len(palavras) > 1 else palavras
    return " ".join(f"{p[0].upper()}." for p in escolhidas)


def _valor_em_centavos(texto: Any) -> int | None:
    try:
        return _centavos(str(texto))
    except ExecucaoFalhou:
        return None


def _rotulo_forma(texto: Any) -> str:
    try:
        return ROTULOS[_forma(str(texto))]
    except ExecucaoFalhou:
        return "não identificada"


class AvisoGestor:
    def __init__(self, host: ModuleHost) -> None:
        config = (
            host.client_config.comprovantes_pagamento
            if host.client_config
            else ComprovantesPagamentoConfig()
        )
        self._host = host
        self._fuso = ZoneInfo(config.fuso)
        self._horario = time.fromisoformat(config.horario_resumo_diario)
        self._engine = StateStore(host.data_root, host.client_id).engine

    def _destinatarios(self) -> list[str]:
        try:
            texto = self._host.secrets.get_do_cliente("avisos_email_destinatarios")
        except SecretNotFound:
            texto = ""
        destinatarios = [d.strip() for d in texto.split(",") if d.strip()]
        if not destinatarios:
            self._host.audit("aviso_email:sem_destinatarios", False)
            return []
        if not email_sender.email_configured():
            self._host.audit("aviso_email:envio_nao_configurado", False)
            return []
        return destinatarios

    def _entregar(self, tipo: str, destinatarios: list[str], assunto: str, corpo: str) -> None:
        for destinatario in destinatarios:
            try:
                email_sender.send_email(destinatario, assunto, corpo)
            except Exception as exc:
                logger.warning("falha ao enviar aviso por e-mail (%s)", type(exc).__name__)
                self._host.audit(f"aviso_email:{tipo}:falhou", False)
            else:
                self._host.audit(f"aviso_email:{tipo}:enviado", True)

    def leitura(
        self,
        dados: Mapping[str, Any],
        pessoa: str | None,
        anexado_por: str,
        motivo: str | None,
        simulado: bool,
    ) -> None:
        """Nunca levanta e não espera o envio: a leitura não depende do e-mail."""
        try:
            destinatarios = self._destinatarios()
            if not destinatarios:
                return
            centavos = dados.get("valor_centavos")
            valor = formatar_brl(int(centavos)) if centavos else "não identificado"
            forma = {"PIX": "Pix", "CARD": "cartão"}.get(str(dados.get("forma")))
            complemento = f" ({forma})" if forma else ""
            situacao = "recusado" if motivo else "apto a lançar"
            linhas = [
                f"Valor: {valor}",
                f"Forma: {forma or 'não identificada'}",
                f"Paciente: {iniciais(pessoa)}",
                f"Anexado por: {anexado_por}, {_agora().astimezone(self._fuso):%d/%m/%Y %H:%M}",
                f"Resultado: {situacao}" + (f" - {motivo}" if motivo else ""),
            ]
            if simulado:
                linhas.append("Leitura simulada: dados fictícios.")
            _fila.submit(
                self._entregar,
                "leitura",
                destinatarios,
                f"Comprovante lido: {valor}{complemento} - {situacao}",
                "\n".join(linhas),
            )
        except Exception as exc:
            logger.warning("falha ao preparar aviso de leitura (%s)", type(exc).__name__)
            self._host.audit("aviso_email:leitura:falhou", False)

    def resumo_diario(self) -> None:
        local = _agora().astimezone(self._fuso)
        if local.time() < self._horario or self._host.leitor_lancamentos is None:
            return
        dia = local.date()
        with Session(self._engine) as session:
            enviado = session.scalar(
                select(ControleRow.valor).where(ControleRow.chave == _CHAVE_RESUMO)
            )
        if enviado and enviado >= dia.isoformat():
            return
        corte = (
            datetime.fromisoformat(enviado)
            if enviado
            else datetime.combine(dia - timedelta(days=1), self._horario, tzinfo=self._fuso)
        )
        lancamentos = []
        for item in self._host.leitor_lancamentos():
            if not item.get("quando"):
                continue
            momento = datetime.fromisoformat(item["quando"])
            if momento.tzinfo is None:
                momento = momento.replace(tzinfo=UTC)
            momento = momento.astimezone(self._fuso)
            if corte < momento <= local:
                lancamentos.append((momento, item))
        if not self._reservar(local) or not lancamentos:
            return
        destinatarios = self._destinatarios()
        if not destinatarios:
            return
        total = 0
        linhas = []
        for momento, item in sorted(lancamentos, key=lambda par: par[0]):
            centavos = _valor_em_centavos(item.get("valor"))
            total += centavos or 0
            quem = item.get("lancado_por_nome") or item.get("lancado_por") or "não informado"
            linha = "  ".join(
                [
                    f"{momento:%H:%M}" if momento.date() == dia else f"{momento:%d/%m %H:%M}",
                    iniciais(item.get("paciente")),
                    formatar_brl(centavos) if centavos else "não identificado",
                    _rotulo_forma(item.get("forma")),
                    str(item.get("origem")),
                    quem,
                ]
            )
            marcas = [
                f"[{rotulo}]"
                for chave, rotulo in (
                    ("valor_corrigido", "valor corrigido"),
                    ("data_corrigida", "data corrigida"),
                    ("valor_diferente_saldo", "diferente do saldo"),
                )
                if item.get(chave)
            ]
            linhas.append(linha + (f"  {' '.join(marcas)}" if marcas else ""))
        quantidade = f"{len(linhas)} lançamento" + ("s" if len(linhas) > 1 else "")
        corpo = [
            f"{quantidade}, total {formatar_brl(total)}",
            "",
            *linhas,
            "",
            "Os nomes completos ficam na Central.",
        ]
        self._entregar(
            "resumo",
            destinatarios,
            f"Resumo dos pagamentos lançados em {dia:%d/%m/%Y}",
            "\n".join(corpo),
        )

    def _reservar(self, momento: datetime) -> bool:
        """Marca antes de enviar: no máximo um resumo por dia, mesmo após reinício. A marca
        também é o corte do próximo, para o lançamento feito depois do horário não se perder."""
        with Session(self._engine) as session:
            session.execute(
                insert(ControleRow).values(chave=_CHAVE_RESUMO, valor="").on_conflict_do_nothing()
            )
            resultado = session.execute(
                update(ControleRow)
                .where(
                    ControleRow.chave == _CHAVE_RESUMO,
                    ControleRow.valor < momento.date().isoformat(),
                )
                .values(valor=momento.isoformat(), atualizado_em=_agora())
            )
            session.commit()
            return resultado.rowcount == 1
