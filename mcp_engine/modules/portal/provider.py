from __future__ import annotations

from typing import Any, Protocol
from urllib.parse import quote, urlsplit

import httpx

from mcp_engine.core.executor import ExecucaoFalhou


class PortalErro(ExecucaoFalhou):
    pass


class PortalConfigInvalida(PortalErro):
    pass


class PortalProvider(Protocol):
    def resumo(self) -> dict[str, list[dict[str, Any]]]: ...

    def salvar_turma(self, slug: str, dados: dict[str, Any]) -> None: ...

    def salvar_aula(self, slug: str, dados: dict[str, Any]) -> None: ...

    def salvar_aluno(self, email: str, dados: dict[str, Any]) -> None: ...

    def convidar(self, email: str) -> dict[str, str]: ...

    def remover(self, tipo: str, identificador: str) -> None: ...


class HttpPortalProvider:
    def __init__(
        self, base_url: str, token: str, *, transport: httpx.BaseTransport | None = None
    ) -> None:
        partes = urlsplit(base_url.strip())
        local = partes.hostname in {"localhost", "127.0.0.1"}
        if (
            partes.scheme not in ({"http", "https"} if local else {"https"})
            or not partes.hostname
            or partes.username
            or partes.password
        ):
            raise PortalConfigInvalida(
                "A URL do portal deve usar HTTPS (HTTP só é aceito em localhost)."
            )
        if not token.strip():
            raise PortalConfigInvalida("O token administrativo do portal está vazio.")
        self._client = httpx.Client(
            base_url=f"{partes.scheme}://{partes.netloc}{partes.path.rstrip('/')}/",
            headers={"Authorization": f"Bearer {token.strip()}", "Accept": "application/json"},
            timeout=httpx.Timeout(10, connect=5),
            follow_redirects=False,
            transport=transport,
        )

    def fechar(self) -> None:
        self._client.close()

    def _chamar(
        self, metodo: str, caminho: str, corpo: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        try:
            resposta = self._client.request(metodo, caminho, json=corpo)
        except httpx.TimeoutException:
            raise PortalErro("O portal não respondeu a tempo.") from None
        except httpx.HTTPError:
            raise PortalErro("Não foi possível falar com o portal.") from None
        if 300 <= resposta.status_code < 400:
            raise PortalErro("O portal tentou redirecionar a solicitação.")
        try:
            dados = resposta.json()
        except ValueError:
            dados = {}
        if resposta.status_code in (401, 403):
            raise PortalErro(
                "O portal recusou o token administrativo. Peça para conferirem a configuração."
            )
        if resposta.status_code >= 400:
            mensagem = dados.get("message") if isinstance(dados, dict) else None
            if (
                resposta.status_code == 409
                and isinstance(dados, dict)
                and dados.get("code") == "TURMA_EM_USO"
            ):
                mensagem = "A turma ainda está em uso por aulas ou alunos no portal."
            raise PortalErro(mensagem or "O portal recusou a operação.")
        return dados if isinstance(dados, dict) else {}

    def resumo(self) -> dict[str, list[dict[str, Any]]]:
        dados = self._chamar("GET", "api/admin/resumo")
        return {chave: list(dados.get(chave) or []) for chave in ("turmas", "aulas", "alunos")}

    def salvar_turma(self, slug: str, dados: dict[str, Any]) -> None:
        self._chamar("PUT", f"api/admin/turmas/{quote(slug, safe='')}", dados)

    def salvar_aula(self, slug: str, dados: dict[str, Any]) -> None:
        self._chamar("PUT", f"api/admin/aulas/{quote(slug, safe='')}", dados)

    def salvar_aluno(self, email: str, dados: dict[str, Any]) -> None:
        self._chamar("PUT", f"api/admin/alunos/{quote(email, safe='')}", dados)

    def convidar(self, email: str) -> dict[str, str]:
        dados = self._chamar("POST", f"api/admin/alunos/{quote(email, safe='')}/convite", {})
        url, expira_em = dados.get("url"), dados.get("expira_em")
        if not isinstance(url, str) or not isinstance(expira_em, str):
            raise PortalErro("O portal devolveu um convite fora do contrato.")
        return {"url": url, "expira_em": expira_em}

    def remover(self, tipo: str, identificador: str) -> None:
        dados = self._chamar("DELETE", f"api/admin/{tipo}/{quote(identificador, safe='')}")
        if dados.get("removido") is not True:
            raise PortalErro("O portal não confirmou a remoção.")
