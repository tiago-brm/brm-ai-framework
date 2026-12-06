"""Provider falso para testes: memória, sem rede. Implementa também o contrato de cadastro
(spec 035), registrando cada gravação com ator e trace_id."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Any

from mcp_engine.modules.agenda.provider import (
    _RECUSAS,
    AgendaErro,
    Agendamento,
    Cliente,
    Endereco,
    FichaCliente,
    Profissional,
    Responsavel,
    Servico,
    StatusSessao,
    Unidade,
)


class FakeAgendaProvider:
    def __init__(
        self,
        agendamentos: Iterable[Agendamento] = (),
        servicos: Iterable[Servico] = (),
        profissionais: Iterable[Profissional] = (),
        clientes: Iterable[Cliente] = (),
    ) -> None:
        self.agendamentos = {a.id: a for a in agendamentos}
        self.servicos = list(servicos)
        self.profissionais = list(profissionais)
        self.clientes = list(clientes)
        self.erro: AgendaErro | None = None
        self.consultas: list[dict[str, object]] = []
        self.fichas: dict[str, FichaCliente] = {}
        self.historicos: dict[str, list[StatusSessao]] = {}
        self.escritas: list[dict[str, Any]] = []
        self.status_escritos: list[dict[str, Any]] = []
        self.pagamentos: list[dict[str, Any]] = []
        self.crps_escritos: list[dict[str, Any]] = []
        self.saldos: dict[str, dict[str, Any]] = {}
        self.recibos: dict[str, dict[str, Any]] = {}
        self.agendamentos_criados: list[dict[str, Any]] = []
        self.unidades_por_profissional: dict[str, list[str]] = {}
        self.unidades: list[Unidade] = []
        self.confirmacoes: list[dict[str, Any]] = []
        self.isencoes: list[dict[str, Any]] = []
        self.multas: dict[str, float] = {}
        self.corte_bonus: str | None = None
        self.aptos_bonus: set[str] = set()
        self.bonus_escritos: list[dict[str, Any]] = []
        self.plano_exclusao_homologacao: dict[str, Any] = {}
        self.simulacoes_exclusao_homologacao: list[dict[str, Any]] = []
        self.execucoes_exclusao_homologacao: list[dict[str, Any]] = []

    def semear(self, *agendamentos: Agendamento) -> None:
        for a in agendamentos:
            self.agendamentos[a.id] = a

    def _checar(self) -> None:
        if self.erro is not None:
            raise self.erro

    def listar_agendamentos(
        self,
        *,
        de: datetime | None = None,
        ate: datetime | None = None,
        status: Iterable[str] = (),
        profissional_id: str | None = None,
        atualizado_desde: datetime | None = None,
    ) -> list[Agendamento]:
        self._checar()
        filtro = {s.upper() for s in status}
        self.consultas.append({"de": de, "ate": ate, "desde": atualizado_desde})
        return sorted(
            (
                a
                for a in self.agendamentos.values()
                if (de is None or a.inicio_utc >= de)
                and (ate is None or a.inicio_utc < ate)
                and (not filtro or a.status in filtro)
                and (profissional_id is None or a.staff_id == profissional_id)
                and (atualizado_desde is None or a.atualizado_em >= atualizado_desde)
            ),
            key=lambda a: (a.atualizado_em, a.id),
        )

    def listar_servicos(self) -> list[Servico]:
        self._checar()
        return list(self.servicos)

    def listar_profissionais(self) -> list[Profissional]:
        self._checar()
        return list(self.profissionais)

    def listar_unidades(self) -> list[Unidade]:
        self._checar()
        return list(self.unidades)

    def unidades_por_staff(self) -> dict[str, set[str]]:
        self._checar()
        return {staff: set(ids) for staff, ids in self.unidades_por_profissional.items()}

    def buscar_clientes(self, busca: str = "", limite: int = 20, offset: int = 0) -> list[Cliente]:
        self._checar()
        achados = [c for c in self.clientes if busca.lower() in c.nome.lower()]
        return achados[offset : offset + limite]

    def obter_agendamento(self, agendamento_id: str) -> Agendamento | None:
        self._checar()
        return self.agendamentos.get(agendamento_id)

    def obter_cliente(
        self,
        customer_id: str,
        *,
        ator: str | None = None,
        trace_id: str | None = None,
        finalidade: str | None = None,
    ) -> FichaCliente | None:
        self._checar()
        return self.fichas.get(customer_id)

    def historico_cliente(self, customer_id: str) -> list[StatusSessao]:
        self._checar()
        if customer_id in self.historicos:
            return list(self.historicos[customer_id])
        return sorted(
            (
                StatusSessao(a.id, a.status, a.inicio_utc)
                for a in self.agendamentos.values()
                if a.customer_id == customer_id
            ),
            key=lambda s: s.inicio_utc,
        )

    def registrar_pagamento(
        self,
        customer_id: str,
        centavos: int,
        metodo: str,
        *,
        recebido_em: datetime,
        referencia: str,
        nota: str | None,
        ator: str,
        trace_id: str | None,
    ) -> dict[str, Any]:
        self._checar()
        if customer_id not in {c.id for c in self.clientes}:
            raise AgendaErro("Paciente não encontrado na Agenda.")
        anterior = next((p for p in self.pagamentos if p["referencia"] == referencia), None)
        if anterior is not None:
            return {**anterior["resposta"], "duplicate": True}
        pid = f"00000000-0000-4000-8000-{len(self.pagamentos) + 1:012d}"
        resposta = {
            "success": True,
            "payment_id": pid,
            "status": "CONFIRMED",
            "duplicate": False,
            "receipt": self._recibo(pid, customer_id, centavos, metodo, ator),
        }
        self.pagamentos.append(
            {
                "customer_id": customer_id,
                "centavos": centavos,
                "metodo": metodo,
                "referencia": referencia,
                "recebido_em": recebido_em,
                "ator": ator,
                "resposta": resposta,
            }
        )
        return resposta

    def criar_agendamento(
        self,
        *,
        customer_id: str,
        service_id: str,
        staff_id: str,
        inicio: datetime,
        unidade_id: str | None,
        nota: str | None,
        chave: str,
        ator: str,
        trace_id: str | None,
    ) -> dict[str, Any]:
        self._checar()
        cliente = next((c for c in self.clientes if c.id == customer_id), None)
        if cliente is None:
            raise AgendaErro(_RECUSAS["CUSTOMER_NOT_FOUND"])
        mesmo = next(
            (
                c
                for c in self.agendamentos_criados
                if c["pedido"] == (customer_id, service_id, staff_id, inicio)
                and self.agendamentos[c["resposta"]["id"]].status != "CANCELLED"
            ),
            None,
        )
        if mesmo is not None:
            return {**mesmo["resposta"], "duplicate": True}
        servico = next((s for s in self.servicos if s.id == service_id and s.disponivel), None)
        if servico is None:
            raise AgendaErro(_RECUSAS["SERVICE_NOT_FOUND"])
        prof = next((p for p in self.profissionais if p.id == staff_id and p.disponivel), None)
        if prof is None:
            raise AgendaErro(_RECUSAS["STAFF_NOT_FOUND"])
        unidades = self.unidades_por_profissional.get(staff_id)
        if unidades is not None:
            if unidade_id is None and len(unidades) == 1:
                unidade_id = unidades[0]
            if unidade_id is None:
                raise AgendaErro(_RECUSAS["LOCATION_REQUIRED"])
            if unidade_id not in unidades:
                raise AgendaErro(_RECUSAS["STAFF_NOT_IN_LOCATION"])
        if inicio < datetime.now(inicio.tzinfo):
            raise AgendaErro(_RECUSAS["PAST_APPOINTMENT"])
        fim = inicio + timedelta(minutes=servico.duracao_min or 30)
        if any(
            a.staff_id == staff_id
            and a.status != "CANCELLED"
            and a.inicio_utc < fim
            and a.inicio_utc + timedelta(minutes=a.duracao_min or 30) > inicio
            for a in self.agendamentos.values()
        ):
            raise AgendaErro(_RECUSAS["SLOT_UNAVAILABLE"])
        novo = Agendamento(
            id=f"n{len(self.agendamentos_criados) + 1}",
            customer_id=customer_id,
            customer_name=cliente.nome,
            customer_phone=None,
            staff_id=staff_id,
            staff_name=prof.nome,
            service_id=service_id,
            service_name=servico.nome,
            preco_centavos=servico.preco_centavos,
            duracao_min=servico.duracao_min,
            inicio_utc=inicio,
            status="WAITING",
            atualizado_em=datetime.now(inicio.tzinfo),
            origem="integracao",
        )
        self.agendamentos[novo.id] = novo
        resposta = {
            "id": novo.id,
            "status": novo.status,
            "scheduled_at": inicio.isoformat(),
            "ends_at": fim.isoformat(),
            "location_id": unidade_id,
            "duplicate": False,
        }
        self.agendamentos_criados.append(
            {
                "pedido": (customer_id, service_id, staff_id, inicio),
                "chave": chave,
                "ator": ator,
                "unidade_id": unidade_id,
                "resposta": resposta,
            }
        )
        return resposta

    def _recibo(
        self, pagamento_id: str, customer_id: str, centavos: int, metodo: str, ator: str
    ) -> dict[str, Any]:
        numero = f"2026-{len(self.recibos) + 1:06d}"
        valor = centavos / 100
        recibo = {
            "number": numero,
            "issued_at": "2026-11-03T15:00:00Z",
            "payment": {
                "id": pagamento_id,
                "external_ref": None,
                "method": metodo,
                "amount": valor,
                "amount_in_words": f"{centavos // 100} reais",
                "received_at": "2026-11-03T15:00:00Z",
                "received_at_local": "2026-11-03T12:00:00-03:00",
                "timezone": "America/Sao_Paulo",
            },
            "issuer": {
                "trade_name": "Clínica Exemplo",
                "legal_name": None,
                "document": None,
                "document_type": None,
                "phone": None,
                "email": None,
                "address": {},
                "logo_url": None,
                "unit": None,
            },
            "payer": {
                "customer_id": customer_id,
                "name": next(c.nome for c in self.clientes if c.id == customer_id),
                "document": {"type": "CPF", "value": "***.***.***-25", "masked": True},
                "financial_guardian": None,
            },
            "professionals": [{"staff_id": "st1", "name": "Ana Souza", "crp": "06/123456"}],
            "coverage": {
                "items": [
                    {
                        "invoice_id": "00000000-0000-4000-9000-000000000001",
                        "competence": "2026-11",
                        "description": "Sessão de psicoterapia",
                        "session_date": "2026-11-03",
                        "amount": valor,
                    }
                ],
                "applied_total": valor,
                "credit_amount": 0,
            },
            "registered_by": {"actor": ator, "trace_id": None},
        }
        self.recibos[pagamento_id] = recibo
        return recibo

    def confirmar_pagamento(
        self, pagamento_id: str, *, ator: str, trace_id: str | None
    ) -> dict[str, Any]:
        self._checar()
        pagamento = next(
            (p for p in self.pagamentos if p["resposta"]["payment_id"] == pagamento_id), None
        )
        if pagamento is None:
            raise AgendaErro("Pagamento não encontrado na Agenda.")
        if pagamento["resposta"]["status"] != "PENDING_REVIEW":
            raise AgendaErro("Este pagamento não está aguardando conferência.")
        recibo = self._recibo(
            pagamento_id,
            pagamento["customer_id"],
            pagamento["centavos"],
            pagamento["metodo"],
            pagamento["ator"],
        )
        pagamento["resposta"].update(status="CONFIRMED", receipt=recibo)
        self.confirmacoes.append({"pagamento_id": pagamento_id, "ator": ator})
        return dict(pagamento["resposta"])

    def recibo_pagamento(
        self, pagamento_id: str, *, ator: str, trace_id: str | None
    ) -> dict[str, Any] | None:
        self._checar()
        return self.recibos.get(pagamento_id)

    def isentar_cobranca(
        self, agendamento_id: str, motivo: str, *, ator: str, trace_id: str | None
    ) -> dict[str, Any]:
        self._checar()
        agendamento = self.agendamentos.get(agendamento_id)
        if agendamento is None:
            raise AgendaErro("Agendamento não encontrado na Agenda.")
        anterior = next((i for i in self.isencoes if i["agendamento_id"] == agendamento_id), None)
        if anterior is not None:
            return {
                "success": True,
                "status": "ALREADY_WAIVED",
                "waived_amount": 0,
                "credit_amount": 0,
                "late_fee_review_required": False,
                "late_fee_waived": 0,
            }
        if agendamento.status not in {"NO_SHOW", "CANCELLED"}:
            raise AgendaErro("Só faltas e cancelamentos tardios podem ter a cobrança isentada.")
        resposta = {
            "success": True,
            "status": "WAIVED",
            "waived_amount": (agendamento.preco_centavos or 0) / 100,
            "credit_amount": 0,
            "late_fee_review_required": False,
            "late_fee_waived": self.multas.get(agendamento_id, 0),
        }
        self.isencoes.append(
            {
                "agendamento_id": agendamento_id,
                "motivo": motivo,
                "ator": ator,
                "trace_id": trace_id,
                "resposta": resposta,
            }
        )
        return resposta

    def politica_bonus_indicacao(self) -> dict[str, Any]:
        self._checar()
        return {"tiers": [], "referral_bonus_new_patients_from": self.corte_bonus}

    def definir_corte_bonus_indicacao(
        self, data_corte: date | None, *, ator: str, trace_id: str | None
    ) -> None:
        self._checar()
        self.corte_bonus = data_corte.isoformat() if data_corte else None
        self.bonus_escritos.append({"corte": self.corte_bonus, "ator": ator})

    def aptidao_bonus_indicacao(self) -> list[dict[str, Any]]:
        self._checar()
        return [
            {
                "staff_id": p.id,
                "name": p.nome,
                "available": True,
                "hired_at": None,
                "crp": p.crp,
                "referral_bonus_eligible": p.id in self.aptos_bonus,
                "patients_6m_count": 0,
                "meets_patient_threshold": False,
            }
            for p in self.profissionais
        ]

    def definir_aptidao_bonus_indicacao(
        self, profissional_id: str, apto: bool, *, ator: str, trace_id: str | None
    ) -> None:
        self._checar()
        if profissional_id not in {p.id for p in self.profissionais}:
            raise AgendaErro("Profissional não encontrado na Agenda.")
        (self.aptos_bonus.add if apto else self.aptos_bonus.discard)(profissional_id)
        self.bonus_escritos.append({"profissional_id": profissional_id, "apto": apto, "ator": ator})

    def definir_crp(
        self, profissional_id: str, crp: str | None, *, ator: str, trace_id: str | None
    ) -> None:
        self._checar()
        alvo = next((p for p in self.profissionais if p.id == profissional_id), None)
        if alvo is None:
            raise AgendaErro("Profissional não encontrado na Agenda.")
        self.profissionais = [
            replace(p, crp=crp) if p.id == profissional_id else p for p in self.profissionais
        ]
        self.crps_escritos.append({"profissional_id": profissional_id, "crp": crp, "ator": ator})

    def saldo_cliente(self, customer_id: str) -> dict[str, Any] | None:
        self._checar()
        return self.saldos.get(customer_id)

    def simular_exclusao_homologacao(
        self,
        *,
        customer_ids: list[str] | None,
        incluir_tabelas_por_telefone: bool,
        ator: str,
        trace_id: str | None,
    ) -> dict[str, Any]:
        self._checar()
        self.simulacoes_exclusao_homologacao.append(
            {
                "customer_ids": customer_ids,
                "incluir_tabelas_por_telefone": incluir_tabelas_por_telefone,
                "ator": ator,
                "trace_id": trace_id,
            }
        )
        return dict(self.plano_exclusao_homologacao)

    def excluir_homologacao(
        self, plan_id: str, token: str, *, ator: str, trace_id: str | None
    ) -> dict[str, Any]:
        self._checar()
        self.execucoes_exclusao_homologacao.append(
            {"plan_id": plan_id, "token": token, "ator": ator, "trace_id": trace_id}
        )
        return {"plan_id": plan_id, "counts": self.plano_exclusao_homologacao.get("counts", {})}

    def atualizar_status(
        self,
        agendamento_id: str,
        status: str,
        *,
        motivo: str | None,
        ator: str,
        trace_id: str | None,
    ) -> None:
        self._checar()
        atual = self.agendamentos.get(agendamento_id)
        if atual is None:
            raise AgendaErro("Agendamento não encontrado na Agenda.")
        self.agendamentos[agendamento_id] = replace(atual, status=status)
        self.status_escritos.append(
            {"agendamento_id": agendamento_id, "status": status, "motivo": motivo, "ator": ator}
        )

    def atualizar_cliente(
        self, customer_id: str, campos: dict[str, Any], *, ator: str, trace_id: str | None
    ) -> None:
        self._checar()
        ficha = self.fichas.get(customer_id)
        if ficha is None:
            raise AgendaErro("Cliente não encontrado na Agenda.")
        self.escritas.append(
            {"customer_id": customer_id, "campos": campos, "ator": ator, "trace_id": trace_id}
        )
        mudancas: dict[str, Any] = {}
        for chave, valor in campos.items():
            if chave == "endereco":
                mudancas["endereco"] = replace(ficha.endereco or Endereco(), **valor)
            elif chave == "responsavel":
                atual = ficha.responsaveis[0] if ficha.responsaveis else Responsavel()
                novos = dict(valor)
                if "endereco" in novos:
                    novos["endereco"] = replace(atual.endereco or Endereco(), **novos["endereco"])
                mudancas["responsaveis"] = (replace(atual, **novos), *ficha.responsaveis[1:])
            elif chave == "nascimento":
                mudancas["nascimento"] = date.fromisoformat(valor)
            else:
                mudancas[chave] = valor
        self.fichas[customer_id] = replace(ficha, **mudancas)
