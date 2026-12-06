from __future__ import annotations

import shutil
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from mcp_engine.core import email_sender
from mcp_engine.core.acoes import AcaoErro
from mcp_engine.core.auth import Role, UserProfile, current_user_var, set_current_user
from mcp_engine.core.identidade import Identidade
from mcp_engine.core.mcp_server import BRMEngine
from mcp_engine.modules.agenda import MODULE, aviso_gestor
from mcp_engine.modules.agenda.comprovante import _favorecido_aprovado
from mcp_engine.modules.agenda.fake import FakeAgendaProvider
from mcp_engine.modules.agenda.provider import Cliente
from tests.test_agenda import ag

RAIZ = Path(__file__).resolve().parent.parent
PIN = "2580"
SEC = Identidade(
    id="sec@cli.test",
    perfil=UserProfile(identity="sec@cli.test", role=Role.VIEWER),
    provedor="local",
    metodo="token",
)
GESTOR = Identidade(
    id="gestor@cli.test",
    perfil=UserProfile(identity="gestor@cli.test", role=Role.ADMIN),
    provedor="local",
    metodo="token",
)
PNG_FICTICIO = b"\x89PNG\r\n\x1a\ncomprovante-ficticio"


@pytest.fixture(autouse=True)
def usuario():
    token = current_user_var.set(None)
    yield
    current_user_var.reset(token)


@pytest.fixture
def fake(monkeypatch) -> FakeAgendaProvider:
    provider = FakeAgendaProvider([ag("a1")])
    provider.clientes = [Cliente("c1", "Maria Silva", None)]
    monkeypatch.setattr(MODULE, "provider_factory", lambda host: provider)
    return provider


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
    resultado = BRMEngine("clinica-piloto", tmp_path / "clients", tmp_path / "data")
    resultado.acoes.atributos.definir_pin("local", SEC.id, PIN, por=SEC.id)
    resultado.acoes.atributos.definir_pin("local", GESTOR.id, PIN, por=GESTOR.id)
    return resultado


def criar(engine: BRMEngine) -> str:
    token = set_current_user(SEC.perfil)
    try:
        return engine.criar_acao("agenda.registrar_comprovante", {"paciente": "Maria Silva"})[
            "acao_id"
        ]
    finally:
        current_user_var.reset(token)


def test_simulado_registra_no_fake_e_deduplica_apos_sucesso(engine, fake) -> None:
    acao = criar(engine)
    assert engine.acoes.receber_arquivo(SEC, acao, PNG_FICTICIO, "ficticio.png")["leitura_simulada"]
    pagina = engine.acoes.abrir(SEC, acao)
    assert pagina["itens"][0]["dados"]["leitura_simulada"] is True
    saida = engine.acoes.confirmar(SEC, acao, PIN)["resultado"][0]
    assert "baixado" in saida["resumo"] and fake.pagamentos[0]["referencia"].startswith("pix:")

    repetida = criar(engine)
    with pytest.raises(AcaoErro, match="já foi registrado"):
        engine.acoes.receber_arquivo(SEC, repetida, PNG_FICTICIO, "ficticio.png")


def test_lista_do_gestor_inclui_comprovante_sem_dados_bancarios(engine) -> None:
    acao = criar(engine)
    engine.acoes.receber_arquivo(SEC, acao, PNG_FICTICIO, "ficticio.png")
    engine.acoes.confirmar(SEC, acao, PIN)
    lista = engine.acoes.pagamentos_lancados(GESTOR)
    assert lista[0]["origem"] == "comprovante" and "pagador" not in str(lista)


@pytest.mark.parametrize(
    ("lido", "aceito"),
    [
        ("Clínica Teste, CNPJ 00.000.000/0001-00", True),
        ("CLINICA TESTE", True),
        ("Clínica Teste 11.111.111/0001-11", False),
        ("Outra Loja", False),
    ],
)
def test_favorecido_confere_pelo_cnpj_ou_pelo_nome(lido, aceito):
    aprovados = ("Clínica Teste 00.000.000/0001-00",)
    assert _favorecido_aprovado(lido, aprovados) is aceito


class FilaSincrona:
    def submit(self, fn, *args):
        fn(*args)


@pytest.fixture
def enviados(monkeypatch) -> list[tuple[str, str, str]]:
    caixa: list[tuple[str, str, str]] = []
    monkeypatch.setenv(
        "BRM_SECRET_CLINICA_PILOTO_AVISOS_EMAIL_DESTINATARIOS", "a@cli.test, b@cli.test"
    )
    monkeypatch.setattr(aviso_gestor, "_fila", FilaSincrona())
    monkeypatch.setattr(email_sender, "email_configured", lambda: True)
    monkeypatch.setattr(email_sender, "send_email", lambda *a: caixa.append(a))
    return caixa


def anexar(engine: BRMEngine, conteudo: bytes = PNG_FICTICIO) -> str:
    acao = criar(engine)
    engine.acoes.receber_arquivo(SEC, acao, conteudo, "ficticio.png")
    return acao


def test_email_por_leitura_so_leva_iniciais(engine, enviados) -> None:
    engine.acoes.atributos.definir_nome("local", SEC.id, "Secretária Teste", por=GESTOR.id)
    anexar(engine)
    destinatario, assunto, corpo = enviados[0]
    assert len(enviados) == 2 and destinatario == "a@cli.test"
    assert assunto == "Comprovante lido: R$ 150,00 (Pix) - apto a lançar"
    assert "Paciente: M. S." in corpo and "Anexado por: Secretária Teste, " in corpo
    assert not any(t in corpo for t in ("Maria", "Silva", "00.000.000", "Demonstração"))

    with pytest.raises(AcaoErro):
        anexar(engine, b"nao e imagem")
    assert enviados[-1][1] == "Comprovante lido: não identificado - recusado"


def test_resumo_diario_sai_uma_vez_mesmo_com_reinicio(
    engine, enviados, monkeypatch, tmp_path
) -> None:
    engine.acoes.confirmar(SEC, anexar(engine), PIN)
    enviados.clear()
    local = datetime.now(ZoneInfo("America/Campo_Grande")).replace(hour=23, minute=59)
    monkeypatch.setattr(aviso_gestor, "_agora", lambda: local)
    engine.extensoes.rotinas["agenda.resumo_pagamentos"]()
    reiniciado = BRMEngine("clinica-piloto", tmp_path / "clients", tmp_path / "data")
    reiniciado.extensoes.rotinas["agenda.resumo_pagamentos"]()
    assert len(enviados) == 2
    _, assunto, corpo = enviados[0]
    assert assunto == f"Resumo dos pagamentos lançados em {local:%d/%m/%Y}"
    assert corpo.startswith("1 lançamento, total R$ 150,00\n\n")
    assert "  M. S.  R$ 150,00  Pix  comprovante  sec@cli.test" in corpo
    assert "Maria" not in corpo


def test_lancamento_depois_do_horario_entra_no_resumo_seguinte(
    engine, enviados, monkeypatch
) -> None:
    agora = datetime.now(ZoneInfo("America/Campo_Grande")).replace(hour=23, minute=59)
    monkeypatch.setattr(aviso_gestor, "_agora", lambda: agora - timedelta(days=1))
    engine.extensoes.rotinas["agenda.resumo_pagamentos"]()
    engine.acoes.confirmar(SEC, anexar(engine), PIN)
    enviados.clear()
    monkeypatch.setattr(aviso_gestor, "_agora", lambda: agora + timedelta(days=1))
    engine.extensoes.rotinas["agenda.resumo_pagamentos"]()
    assert enviados[0][2].startswith("1 lançamento, total R$ 150,00")


def test_sem_destinatarios_nada_e_enviado(engine, enviados, monkeypatch) -> None:
    monkeypatch.delenv("BRM_SECRET_CLINICA_PILOTO_AVISOS_EMAIL_DESTINATARIOS")
    anexar(engine)
    assert enviados == []
