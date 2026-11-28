from __future__ import annotations

import re
import shutil
from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse

from mcp_engine.core.executor import ExecucaoFalhou, Handler, HandlerContext
from mcp_engine.modules import ModuleHost
from mcp_engine.vault.markdown import parse_note

_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,79}$")
_EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_TIPOS = {"turmas", "aulas", "alunos"}


def _texto(
    args: dict[str, Any], campo: str, *, maximo: int = 500, obrigatorio: bool = True
) -> str | None:
    valor = args.get(campo)
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        if obrigatorio:
            raise ExecucaoFalhou(f"Informe {campo}.")
        return None
    if not isinstance(valor, str):
        raise ExecucaoFalhou(f"{campo} deve ser texto.")
    valor = valor.strip()
    if len(valor) > maximo:
        raise ExecucaoFalhou(f"{campo} excede {maximo} caracteres.")
    return valor


def _bool(args: dict[str, Any], campo: str) -> bool:
    if not isinstance(args.get(campo), bool):
        raise ExecucaoFalhou(f"{campo} deve ser verdadeiro ou falso.")
    return args[campo]


def _lista(args: dict[str, Any], campo: str) -> list[str]:
    valor = args.get(campo)
    if not isinstance(valor, list) or not valor:
        raise ExecucaoFalhou(f"{campo} deve ter ao menos um item.")
    itens = [_texto({campo: item}, campo, maximo=120) for item in valor]
    return list(dict.fromkeys(item for item in itens if item))


def _slug(args: dict[str, Any]) -> str:
    slug = _texto(args, "slug", maximo=80)
    if not _SLUG.fullmatch(slug or ""):
        raise ExecucaoFalhou("slug inválido: use minúsculas, números e hífens.")
    return slug or ""


def _email(args: dict[str, Any]) -> str:
    email = (_texto(args, "email", maximo=254) or "").lower()
    if not _EMAIL.fullmatch(email):
        raise ExecucaoFalhou("email inválido.")
    return email


def _youtube(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    if urlparse(url).scheme != "https" or host not in {
        "youtube.com",
        "www.youtube.com",
        "youtu.be",
    }:
        raise ExecucaoFalhou("youtube_url deve ser um link HTTPS do YouTube.")
    return url


def _caminho(tipo: str, chave: str) -> str:
    seguro = chave.replace("@", "_at_").replace(".", "_") if tipo == "alunos" else chave
    return f"portal/{tipo}/{seguro}.md"


def _notas(host: ModuleHost, tipo: str) -> list[dict[str, Any]]:
    if host.vault_root is None:
        raise ExecucaoFalhou("O segundo cérebro não está disponível neste cliente.")
    pasta = host.vault_root / "portal" / tipo
    if not pasta.is_dir():
        return []
    saida = []
    for arquivo in sorted(pasta.glob("*.md")):
        nota = parse_note(arquivo, host.vault_root, host.client_id)
        dados = dict(nota.frontmatter)
        dados.pop("title", None)
        dados.pop("_brm_path", None)
        if not dados.get("arquivada"):
            saida.append(dados)
    return saida


def _nota(host: ModuleHost, tipo: str, chave: str) -> dict[str, Any] | None:
    campo = "email" if tipo == "alunos" else "slug"
    return next((n for n in _notas(host, tipo) if n.get(campo) == chave), None)


def _salvar_nota(host: ModuleHost, tipo: str, chave: str, dados: dict[str, Any]) -> None:
    titulo = dados.get("nome") or dados.get("titulo") or chave
    corpo = "Cadastro administrado pelo módulo Portal."
    host.add_vault_note(
        str(titulo),
        corpo,
        {**dados, "tipo": f"portal_{tipo[:-1]}", "_brm_path": _caminho(tipo, chave)},
    )


def _arquivar_nota(host: ModuleHost, tipo: str, chave: str) -> None:
    if host.vault_root is None:
        raise ExecucaoFalhou("O segundo cérebro não está disponível neste cliente.")
    origem = host.vault_root / _caminho(tipo, chave)
    if origem.exists():
        destino = host.vault_root / "portal" / "arquivados" / tipo / origem.name
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(origem), str(destino))
        if host.reindex_vault:
            host.reindex_vault()


def criar_handlers(host: ModuleHost, abrir_provider: Callable[[], Any]) -> dict[str, Handler]:
    def salvar_turma(ctx: HandlerContext, args: dict[str, Any]) -> dict[str, Any]:
        slug = _slug(args)
        dados = {
            "slug": slug,
            "nome": _texto(args, "nome", maximo=160),
            "ativa": _bool(args, "ativa"),
        }
        _salvar_nota(host, "turmas", slug, {**dados, "portal_pendente": True})
        try:
            with abrir_provider() as provider:
                provider.salvar_turma(slug, {k: dados[k] for k in ("nome", "ativa")})
        except ExecucaoFalhou as exc:
            return {
                "status": "salvo no segundo cérebro, pendente de envio ao portal",
                "aviso": exc.reason,
            }
        _salvar_nota(host, "turmas", slug, {**dados, "portal_pendente": False})
        return {"status": "salvo no segundo cérebro e enviado ao portal"}

    def salvar_aula(ctx: HandlerContext, args: dict[str, Any]) -> dict[str, Any]:
        slug = _slug(args)
        ordem = args.get("ordem")
        if isinstance(ordem, bool) or not isinstance(ordem, int) or ordem < 0:
            raise ExecucaoFalhou("ordem deve ser um número inteiro não negativo.")
        dados = {
            "slug": slug,
            "titulo": _texto(args, "titulo", maximo=200),
            "modulo": _texto(args, "modulo", maximo=160),
            "youtube_url": _youtube(_texto(args, "youtube_url", maximo=1000) or ""),
            "turmas": _lista(args, "turmas"),
            "ordem": ordem,
            "publicada": _bool(args, "publicada"),
        }
        descricao = _texto(args, "descricao", maximo=2000, obrigatorio=False)
        if descricao is not None:
            dados["descricao"] = descricao
        _salvar_nota(host, "aulas", slug, {**dados, "portal_pendente": True})
        try:
            with abrir_provider() as provider:
                provider.salvar_aula(slug, {k: v for k, v in dados.items() if k != "slug"})
        except ExecucaoFalhou as exc:
            return {
                "status": "salvo no segundo cérebro, pendente de envio ao portal",
                "aviso": exc.reason,
            }
        _salvar_nota(host, "aulas", slug, {**dados, "portal_pendente": False})
        return {"status": "salvo no segundo cérebro e enviado ao portal"}

    def salvar_aluno(ctx: HandlerContext, args: dict[str, Any]) -> dict[str, Any]:
        email = _email(args)
        dados = {
            "email": email,
            "nome": _texto(args, "nome", maximo=160),
            "turmas": _lista(args, "turmas"),
            "ativo": _bool(args, "ativo"),
        }
        _salvar_nota(host, "alunos", email, {**dados, "portal_pendente": True})
        try:
            with abrir_provider() as provider:
                provider.salvar_aluno(email, {k: v for k, v in dados.items() if k != "email"})
        except ExecucaoFalhou as exc:
            return {
                "status": "salvo no segundo cérebro, pendente de envio ao portal",
                "aviso": exc.reason,
            }
        _salvar_nota(host, "alunos", email, {**dados, "portal_pendente": False})
        return {"status": "salvo no segundo cérebro e enviado ao portal"}

    def desativar_aluno(ctx: HandlerContext, args: dict[str, Any]) -> dict[str, Any]:
        email = _email(args)
        atual = _nota(host, "alunos", email)
        if atual is None:
            raise ExecucaoFalhou("Aluno não encontrado no segundo cérebro.")
        return salvar_aluno(ctx, {**atual, "email": email, "ativo": False})

    def remover(tipo: str, campo: str) -> Handler:
        def executar(ctx: HandlerContext, args: dict[str, Any]) -> dict[str, Any]:
            chave = _email(args) if campo == "email" else _slug(args)
            if _nota(host, tipo, chave) is None:
                raise ExecucaoFalhou("Cadastro não encontrado no segundo cérebro.")
            with abrir_provider() as provider:
                provider.remover(tipo, chave)
            _arquivar_nota(host, tipo, chave)
            return {"removido": True, "arquivado_no_segundo_cerebro": True}

        return executar

    def listar(tipo: str) -> Handler:
        def executar(ctx: HandlerContext, args: dict[str, Any]) -> dict[str, Any]:
            return {tipo: _notas(host, tipo)}

        return executar

    def link(tipo: str) -> Handler:
        def executar(ctx: HandlerContext, args: dict[str, Any]) -> dict[str, Any]:
            slug = _slug(args)
            with abrir_provider() as provider:
                resumo = provider.resumo()
            item = next((i for i in resumo[tipo] if i.get("slug") == slug), None)
            if not item or not isinstance(item.get("url"), str):
                raise ExecucaoFalhou("Link não encontrado no portal.")
            nome = item.get("titulo") or item.get("nome") or slug
            return {"url": item["url"], "mensagem": f"Olá! Segue o link de {nome}: {item['url']}"}

        return executar

    def primeiro_acesso(ctx: HandlerContext, args: dict[str, Any]) -> dict[str, Any]:
        email = _email(args)
        with abrir_provider() as provider:
            convite = provider.convidar(email)
        return {
            "url": convite["url"],
            "expira_em": convite["expira_em"],
            "mensagem": (
                f"Olá! Para definir sua senha de acesso ao portal, use este link: {convite['url']}"
            ),
        }

    def sincronizar(ctx: HandlerContext, args: dict[str, Any]) -> dict[str, Any]:
        enviados = {"turmas": 0, "aulas": 0, "alunos": 0}
        try:
            with abrir_provider() as provider:
                for tipo in ("turmas", "aulas", "alunos"):
                    for dados in _notas(host, tipo):
                        chave = dados["email"] if tipo == "alunos" else dados["slug"]
                        corpo = {
                            k: v
                            for k, v in dados.items()
                            if k not in {"slug", "email", "portal_pendente", "tipo"}
                        }
                        getattr(provider, f"salvar_{tipo[:-1]}")(chave, corpo)
                        _salvar_nota(host, tipo, chave, {**dados, "portal_pendente": False})
                        enviados[tipo] += 1
        except ExecucaoFalhou as exc:
            return {"status": "sincronização pendente", "erro": exc.reason, "enviados": enviados}
        return {"status": "sincronização concluída", "enviados": enviados}

    return {
        "listar_turmas": listar("turmas"),
        "listar_aulas": listar("aulas"),
        "listar_alunos": listar("alunos"),
        "salvar_turma": salvar_turma,
        "salvar_aula": salvar_aula,
        "salvar_aluno": salvar_aluno,
        "desativar_aluno": desativar_aluno,
        "remover_aluno": remover("alunos", "email"),
        "remover_aula": remover("aulas", "slug"),
        "remover_turma": remover("turmas", "slug"),
        "link_aula": link("aulas"),
        "link_turma": link("turmas"),
        "link_primeiro_acesso": primeiro_acesso,
        "sincronizar": sincronizar,
    }
