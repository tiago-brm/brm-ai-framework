from __future__ import annotations

import json
import shutil
from pathlib import Path

import yaml

from mcp_engine.core.auth import Role, UserProfile, current_user_var, set_current_user
from mcp_engine.core.identidade import Identidade
from mcp_engine.core.mcp_server import BRMEngine
from mcp_engine.modules.portal import MODULE
from mcp_engine.modules.portal.fake import FakePortalProvider
from mcp_engine.modules.portal.provider import PortalErro
from mcp_engine.vault.markdown import parse_note, serialize_note

RAIZ = Path(__file__).resolve().parent.parent


class VaultRapido:
    def __init__(self, root: Path) -> None:
        self.root = root

    def _notas(self, client_id: str):
        return tuple(parse_note(p, self.root, client_id) for p in self.root.rglob("*.md"))

    def add_note(self, client_id: str, title: str, content: str, frontmatter=None):
        dados = dict(frontmatter or {})
        caminho = Path(dados.pop("_brm_path", f"{title}.md"))
        destino = self.root / caminho
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(serialize_note(title, content, dados))
        return parse_note(destino, self.root, client_id)

    def reindex(self, client_id: str) -> int:
        return len(self._notas(client_id))

    def search(self, client_id: str, query: str, limit: int = 10):
        return self._notas(client_id)[:limit]

    def list_notes(self, client_id: str):
        return self._notas(client_id)

    def get_related(self, client_id: str, note_id: str):
        return ()


def _ident(email: str, role: Role) -> Identidade:
    return Identidade(email, UserProfile(identity=email, role=role), "local", "token", email)


def _resultado(resposta: dict) -> dict:
    return json.loads(resposta["result"])


def _engine(
    tmp_path: Path, monkeypatch, *, restringir_remocao: bool = False
) -> tuple[BRMEngine, FakePortalProvider]:
    destino = tmp_path / "clients" / "clinica-piloto"
    shutil.copytree(
        RAIZ / "clients" / "clinica-piloto", destino, ignore=shutil.ignore_patterns("*.db")
    )
    config = destino / "config" / "client_config.yaml"
    config.write_text(
        config.read_text().replace(
            "vault_root: clients/clinica-piloto/vault", f"vault_root: {destino / 'vault'}"
        )
    )
    if restringir_remocao:
        rules = destino / "config" / "rules.yaml"
        dados = yaml.safe_load(rules.read_text())
        dados["rules"].append(
            {
                "id": "portal-remover-aluno-so-gerente",
                "description": "teste",
                "condition": {
                    "and": [
                        {"==": [{"var": "skill_name"}, "portal_remover_aluno"]},
                        {"==": [{"var": "actor_role"}, "viewer"]},
                    ]
                },
                "effect": "deny",
                "message": "Remover aluno do portal é restrito ao gestor.",
            }
        )
        rules.write_text(yaml.safe_dump(dados, allow_unicode=True, sort_keys=False))
    fake = FakePortalProvider()
    monkeypatch.setattr(MODULE, "provider_factory", lambda host: fake)
    return (
        BRMEngine(
            "clinica-piloto",
            tmp_path / "clients",
            tmp_path / "data",
            vault_provider=VaultRapido(destino / "vault"),
        ),
        fake,
    )


def test_salva_no_vault_e_sincroniza_pendente(tmp_path: Path, monkeypatch) -> None:
    engine, fake = _engine(tmp_path, monkeypatch)
    token = current_user_var.set(None)
    try:
        set_current_user(UserProfile(identity="chat@clinica.test", role=Role.VIEWER))
        fake.erro = PortalErro("indisponível")
        resposta = engine.call_skill(
            "portal_salvar_turma", {"slug": "pos-2027", "nome": "Pós 2027", "ativa": True}
        )
        assert (
            _resultado(resposta)["status"]
            == "salvo no segundo cérebro, pendente de envio ao portal"
        )
        nota = tmp_path / "clients" / "clinica-piloto" / "vault" / "portal/turmas/pos-2027.md"
        assert nota.is_file() and "portal_pendente: true" in nota.read_text()
        fake.erro = None
        assert _resultado(engine.call_skill("portal_sincronizar", {}))["enviados"]["turmas"] == 1
        assert fake.turmas["pos-2027"]["nome"] == "Pós 2027"
    finally:
        current_user_var.reset(token)


def test_vault_portal_nao_aparece_para_viewer(tmp_path: Path, monkeypatch) -> None:
    engine, _ = _engine(tmp_path, monkeypatch)
    token = current_user_var.set(None)
    try:
        set_current_user(UserProfile(identity="admin@clinica.test", role=Role.ADMIN))
        engine.call_skill(
            "portal_salvar_aula",
            {
                "slug": "introducao",
                "titulo": "Introdução",
                "modulo": "Módulo 1",
                "youtube_url": "https://youtu.be/abc",
                "turmas": ["pos-2027"],
                "ordem": 1,
                "publicada": True,
            },
        )
        set_current_user(UserProfile(identity="chat@clinica.test", role=Role.VIEWER))
        assert all(
            nota["frontmatter"].get("tipo") != "portal_aula"
            for nota in engine.vault_search("Introdução")["notes"]
        )
    finally:
        current_user_var.reset(token)


def test_remocao_pode_ser_restringida_por_configuracao_e_central(
    tmp_path: Path, monkeypatch
) -> None:
    engine, fake = _engine(tmp_path, monkeypatch, restringir_remocao=True)
    token = current_user_var.set(None)
    try:
        fake.alunos["a@teste.com"] = {"nome": "A", "turmas": ["pos"], "ativo": True}
        fake.alunos["b@teste.com"] = {"nome": "B", "turmas": ["pos"], "ativo": True}
        set_current_user(UserProfile(identity="admin@clinica.test", role=Role.ADMIN))
        for email in ("a@teste.com", "b@teste.com"):
            engine.call_skill(
                "portal_salvar_aluno",
                {"email": email, "nome": email, "turmas": ["pos"], "ativo": True},
            )
        set_current_user(UserProfile(identity="chat@clinica.test", role=Role.VIEWER))
        assert not engine.call_skill("portal_remover_aluno", {"email": "a@teste.com"})["allowed"]
        set_current_user(UserProfile(identity="admin@clinica.test", role=Role.ADMIN))
        assert engine.call_skill("portal_remover_aluno", {"email": "a@teste.com"})["allowed"]
        admin = _ident("admin@clinica.test", Role.ADMIN)
        engine.acoes.atributos.definir_pin("local", admin.id, "7391", por=admin.id)
        criada = engine.acoes.criar(
            admin,
            [
                {
                    "tipo": "nucleo.executar_skill",
                    "argumentos": {
                        "skill": "portal_remover_aluno",
                        "argumentos": {"email": "b@teste.com"},
                    },
                }
            ],
        )
        assert engine.acoes.confirmar(admin, criada["acao_id"], "7391")["status"] == "confirmada"
    finally:
        current_user_var.reset(token)
