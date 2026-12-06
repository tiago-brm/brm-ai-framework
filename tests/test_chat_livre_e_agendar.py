"""O chat só agenda e vê as sessões do dia sem a Central; o resto exige a Central."""

from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import yaml

from mcp_engine.core.auth import Role, UserProfile, current_user_var, set_current_user
from mcp_engine.core.mcp_server import BRMEngine, build_server
from mcp_engine.modules.agenda import MODULE
from mcp_engine.modules.agenda.fake import FakeAgendaProvider
from mcp_engine.modules.agenda.provider import (
    AgendaErro,
    Cliente,
    HttpAgendaCadastroProvider,
    Profissional,
    Servico,
    Unidade,
)

RAIZ = Path(__file__).resolve().parent.parent
LIVRES = {
    "agenda_sessoes",
    "agendar_paciente",
    "criar_acao",
    "criar_lote_acoes",
    "status_da_acao",
    "tipos_de_acao",
    "portal_listar_turmas",
    "portal_listar_aulas",
    "portal_listar_alunos",
    "portal_salvar_turma",
    "portal_salvar_aula",
    "portal_salvar_aluno",
    "portal_desativar_aluno",
    "portal_remover_aluno",
    "portal_remover_aula",
    "portal_remover_turma",
    "portal_link_aula",
    "portal_link_turma",
    "portal_link_primeiro_acesso",
    "portal_sincronizar",
}


@pytest.fixture
def fake(monkeypatch) -> FakeAgendaProvider:
    f = FakeAgendaProvider(
        servicos=[Servico("s1", "Sessão individual", 15000, 50, True)],
        profissionais=[Profissional("p1", "Ana Souza", "psi", True)],
        clientes=[Cliente("c1", "Maria Silva", None), Cliente("c2", "Maria Souza", None)],
    )
    monkeypatch.setattr(MODULE, "provider_factory", lambda host: f)
    return f


@pytest.fixture
def engine(tmp_path: Path, fake) -> BRMEngine:
    origem = RAIZ / "clients" / "clinica-piloto"
    destino = tmp_path / "clients" / "clinica-piloto"
    shutil.copytree(origem, destino, ignore=shutil.ignore_patterns("*.db"))
    cfg = destino / "config" / "client_config.yaml"
    cfg.write_text(
        cfg.read_text().replace(
            "vault_root: clients/clinica-piloto/vault", f"vault_root: {destino / 'vault'}"
        )
    )
    token = current_user_var.set(None)
    yield BRMEngine("clinica-piloto", tmp_path / "clients", tmp_path / "data")
    current_user_var.reset(token)


def amanha() -> str:
    return (datetime.now(UTC) + timedelta(days=2)).date().isoformat()


def agendar(engine, **extra):
    set_current_user(UserProfile(identity="chat@x", role=Role.VIEWER))
    args = {
        "paciente": "Maria Silva",
        "servico": "Sessão individual",
        "profissional": "Ana Souza",
        "data": amanha(),
        "hora": "14:30",
        **extra,
    }
    return engine.call_skill("agendar_paciente", args)


def test_agenda_o_paciente_sem_central_e_repetir_nao_duplica(engine, fake) -> None:
    r = agendar(engine)
    assert r["allowed"] is True, r
    assert fake.agendamentos_criados[0]["ator"] == "chat@x"
    assert json.loads(r["result"])["ja_estava_agendado"] is False
    assert json.loads(agendar(engine)["result"])["ja_estava_agendado"] is True
    assert len(fake.agendamentos_criados) == 1


@pytest.mark.parametrize(
    ("extra", "trecho"),
    [
        ({"paciente": "Maria"}, "nome completo"),
        ({"paciente": "Fulano"}, "não encontrado"),
        ({"data": "2020-01-01"}, "futuro"),
        ({"hora": "25:00"}, "Hora inválida"),
    ],
)
def test_entrada_invalida_nao_chega_a_agenda(engine, fake, extra, trecho) -> None:
    r = agendar(engine, **extra)
    assert trecho in str(r) and fake.agendamentos_criados == []


def test_conflito_de_horario_vem_da_agenda(engine, fake) -> None:
    assert agendar(engine)["allowed"] is True
    r = agendar(engine, paciente="Maria Souza")
    assert "Conflito de horário" in str(r)


def test_unidade_pelo_nome_e_na_previa_da_central(engine, fake) -> None:
    fake.unidades = [Unidade("u1", "Unidade Adolescentes"), Unidade("u2", "Unidade Infância")]
    fake.unidades_por_profissional = {"p1": ["u1", "u2"]}
    nomes = "Unidade Adolescentes, Unidade Infância"
    for extra in ({}, {"unidade": "unidade"}, {"unidade": "Centro"}):
        assert nomes in str(agendar(engine, **extra))
    assert fake.agendamentos_criados == []
    r = agendar(engine, unidade="infancia")
    assert fake.agendamentos_criados[0]["unidade_id"] == "u2"
    assert json.loads(r["result"])["unidade"] == "Unidade Infância"

    tipo = engine.extensoes.acoes.get("nucleo.executar_skill")
    args = {"profissional": "Ana Souza", "unidade": "adolesc"}
    previa = tipo.carregar(None, {"skill": "agendar_paciente", "argumentos": args})
    assert previa.resumo.endswith("Unidade: Unidade Adolescentes")


@pytest.mark.parametrize(
    ("status", "corpo", "esperado"),
    [
        (201, {"data": {"id": "a1", "status": "WAITING"}}, False),
        (200, {"data": {"id": "a1", "status": "WAITING"}}, True),
        (409, {"code": "SLOT_OUTSIDE_SCHEDULE"}, "fora da agenda"),
        (404, {"code": "CUSTOMER_NOT_FOUND"}, "Paciente não encontrado"),
    ],
)
def test_contrato_http_da_criacao(status, corpo, esperado) -> None:
    pedidos: list[httpx.Request] = []

    def responder(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(pedido)
        return httpx.Response(status, json=corpo)

    uid = "00000000-0000-4000-8000-000000000001"
    provider = HttpAgendaCadastroProvider(
        "https://agenda.exemplo", "chave", transport=httpx.MockTransport(responder)
    )
    args = {
        "customer_id": uid,
        "service_id": uid,
        "staff_id": uid,
        "inicio": datetime.now(UTC) + timedelta(days=2),
        "unidade_id": None,
        "nota": None,
        "chave": "k",
        "ator": "chat@x",
        "trace_id": "t1",
    }
    if isinstance(esperado, str):
        with pytest.raises(AgendaErro, match=esperado):
            provider.criar_agendamento(**args)
    else:
        assert provider.criar_agendamento(**args)["duplicate"] is esperado
    assert pedidos[0].url.path == "/api/v1/clinic/appointments"
    assert set(json.loads(pedidos[0].content)) == {
        "customer_id",
        "service_id",
        "staff_id",
        "starts_at",
    }
    assert pedidos[0].headers["x-brm-actor"] == "chat@x"


def test_contrato_http_das_unidades() -> None:
    corpos = {
        "/api/v1/clinic/locations": [{"id": "u1", "name": "Centro"}],
        "/api/v1/clinic/staff-locations": [
            {"staff_id": "p1", "location_id": "u1", "is_active": True},
            {"staff_id": "p1", "location_id": "u2", "is_active": False},
        ],
    }
    provider = HttpAgendaCadastroProvider(
        "https://agenda.exemplo",
        "chave",
        transport=httpx.MockTransport(
            lambda p: httpx.Response(200, json={"data": corpos[p.url.path]})
        ),
    )
    assert provider.listar_unidades() == [Unidade("u1", "Centro")]
    assert provider.unidades_por_staff() == {"p1": {"u1"}}


def test_viewer_so_alcanca_a_lista_livre(engine) -> None:
    server = build_server(engine)
    todas = [t.name for t in server._tool_manager.list_tools()]
    cfg = yaml.safe_load((RAIZ / "clients/clinica-piloto/config/client_config.yaml").read_text())
    assert set(cfg["tools_livres_do_viewer"]) == LIVRES
    permitidas = {n for n in todas if engine.user_store.is_tool_allowed(Role.VIEWER, n, "deny")}
    assert permitidas == LIVRES
    assert not engine.user_store.is_tool_allowed(Role.VIEWER, "call_skill", "deny")
    assert engine.user_store.is_tool_allowed(Role.ADMIN, "consultar_financeiro", "deny")
