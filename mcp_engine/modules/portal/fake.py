from __future__ import annotations

from typing import Any

from mcp_engine.modules.portal.provider import PortalErro


class FakePortalProvider:
    def __init__(self) -> None:
        self.turmas: dict[str, dict[str, Any]] = {}
        self.aulas: dict[str, dict[str, Any]] = {}
        self.alunos: dict[str, dict[str, Any]] = {}
        self.erro: PortalErro | None = None

    def _checar(self) -> None:
        if self.erro:
            raise self.erro

    def resumo(self) -> dict[str, list[dict[str, Any]]]:
        self._checar()
        return {
            "turmas": [
                {"slug": k, "url": f"https://portal.test/turmas/{k}", **v}
                for k, v in self.turmas.items()
            ],
            "aulas": [
                {"slug": k, "url": f"https://portal.test/aulas/{k}", **v}
                for k, v in self.aulas.items()
            ],
            "alunos": [{"email": k, "senha_definida": False, **v} for k, v in self.alunos.items()],
        }

    def salvar_turma(self, slug: str, dados: dict[str, Any]) -> None:
        self._checar()
        self.turmas[slug] = dict(dados)

    def salvar_aula(self, slug: str, dados: dict[str, Any]) -> None:
        self._checar()
        self.aulas[slug] = dict(dados)

    def salvar_aluno(self, email: str, dados: dict[str, Any]) -> None:
        self._checar()
        self.alunos[email] = dict(dados)

    def convidar(self, email: str) -> dict[str, str]:
        self._checar()
        if email not in self.alunos:
            raise PortalErro("Aluno não encontrado no portal.")
        return {"url": f"https://portal.test/convite/{email}", "expira_em": "2026-12-01T12:00:00Z"}

    def remover(self, tipo: str, identificador: str) -> None:
        self._checar()
        tabela = {"turmas": self.turmas, "aulas": self.aulas, "alunos": self.alunos}[tipo]
        tabela.pop(identificador, None)
