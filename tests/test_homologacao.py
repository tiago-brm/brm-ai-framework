from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, cast
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from mcp_engine.core.acoes import AcaoErro
from mcp_engine.core.auth import Role, UserProfile, current_user_var, set_current_user
from mcp_engine.core.executor import HandlerRegistry
from mcp_engine.core.identidade import Identidade
from mcp_engine.core.mcp_server import BRMEngine
from mcp_engine.modules import ModuleHost, NamespacedHandlers
from mcp_engine.modules.agenda.fake import FakeAgendaProvider
from mcp_engine.modules.agenda.homologacao import tipo_excluir_homologacao

PIN = "2580"
PLAN_ID = str(uuid4())
DIGEST = "a" * 64


class Segredos:
    def __init__(self, chave: str) -> None:
        self._chave = chave

    def get(self, nome: str) -> str:
        assert nome == "agenda_purge_signing_key"
        return self._chave


def identidade(email: str, role: Role) -> Identidade:
    return Identidade(
        id=email,
        perfil=UserProfile(identity=email, role=role),
        provedor="local",
        metodo="token",
        email=email,
    )


def configurar(tmp_path: Path) -> BRMEngine:
    config = tmp_path / "cfg" / "tenant" / "config"
    config.mkdir(parents=True)
    (config / "rules.yaml").write_text("schema_version: 1\nclient_id: tenant\nrules: []\n")
    (config / "skills.yaml").write_text("schema_version: 1\nclient_id: tenant\nskills: []\n")
    (config / "client_config.yaml").write_text(
        "client_id: tenant\ndomain_allowlist: [api.example.com]\n"
        "central_acoes:\n  url_base: https://central.example.test\n"
    )
    return BRMEngine("tenant", tmp_path / "cfg", tmp_path / "data")


@pytest.fixture
def ambiente(tmp_path: Path):
    private = Ed25519PrivateKey.generate()
    private_pem = private.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    public_pem = private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    ).decode()
    engine = configurar(tmp_path)
    provider = FakeAgendaProvider()
    provider.plano_exclusao_homologacao = {
        "plan_id": PLAN_ID,
        "digest": DIGEST,
        "counts": {"customers": 1, "appointments": 2},
    }

    @contextmanager
    def abrir(_: ModuleHost) -> Iterator[FakeAgendaProvider]:
        yield provider

    host = ModuleHost(
        module="agenda",
        client_id="tenant",
        data_root=tmp_path / "data",
        handlers=NamespacedHandlers("agenda", HandlerRegistry()),
        secrets=cast(Any, Segredos(private_pem)),
        add_vault_note=lambda *args, **kwargs: None,
        audit=lambda *args, **kwargs: None,
    )
    engine.extensoes.acoes.registrar_do_modulo(
        "agenda", tipo_excluir_homologacao(host, abrir)
    )
    super_admin = identidade("super@tenant.test", Role.SUPER_ADMIN)
    engine.acoes.atributos.definir_pin("local", super_admin.id, PIN, por=super_admin.id)
    return engine, provider, public_pem, super_admin


def criar(engine: BRMEngine, quem: Identidade) -> str:
    token = set_current_user(quem.perfil)
    try:
        resposta = engine.acoes.criar(
            quem,
            [
                {
                    "tipo": "agenda.excluir_homologacao",
                    "argumentos": {"plan_id": PLAN_ID, "digest": DIGEST},
                }
            ],
        )
    finally:
        current_user_var.reset(token)
    assert resposta["allowed"]
    return resposta["acao_id"]


def test_viewer_e_admin_nao_abrem_exclusao_homologacao(ambiente) -> None:
    engine, _, _, super_admin = ambiente
    acao_id = criar(engine, super_admin)
    for role in (Role.VIEWER, Role.ADMIN):
        with pytest.raises(AcaoErro, match="não pode abrir"):
            engine.acoes.abrir(identidade(f"{role.value}@tenant.test", role), acao_id)


def test_confirmacao_por_pin_assina_e_chama_provider_uma_vez(ambiente) -> None:
    engine, provider, public_pem, super_admin = ambiente
    acao_id = criar(engine, super_admin)

    saida = engine.acoes.confirmar(super_admin, acao_id, PIN)

    assert saida["status"] == "confirmada"
    assert len(provider.execucoes_exclusao_homologacao) == 1
    token = provider.execucoes_exclusao_homologacao[0]["token"]
    claims = jwt.decode(
        token,
        public_pem,
        algorithms=["EdDSA"],
        audience="agenda-purge",
        issuer="brm-central",
    )
    assert claims["tenant_id"] == "tenant"
    assert claims["plan_id"] == PLAN_ID and claims["digest"] == DIGEST
    assert claims["acao_id"] == acao_id and claims["confirmado_por"] == super_admin.id
    assert claims["metodo"] == "pin" and claims["exp"] - claims["iat"] == 300


def test_digest_alterado_nao_chama_exclusao(ambiente) -> None:
    engine, provider, _, super_admin = ambiente
    acao_id = criar(engine, super_admin)
    engine.acoes.abrir(super_admin, acao_id)
    provider.plano_exclusao_homologacao["digest"] = "b" * 64

    with pytest.raises(AcaoErro, match="mudou"):
        engine.acoes.confirmar(super_admin, acao_id, PIN)

    assert provider.execucoes_exclusao_homologacao == []


def test_token_nunca_vai_para_auditoria(ambiente) -> None:
    engine, provider, _, super_admin = ambiente
    acao_id = criar(engine, super_admin)
    engine.acoes.confirmar(super_admin, acao_id, PIN)

    token = provider.execucoes_exclusao_homologacao[0]["token"]
    eventos = list(engine._audit_sink.iter_events("tenant"))
    assert token not in "\n".join(str(event.details) for event in eventos)
    assert token not in str(engine.acoes.status(super_admin, acao_id))
