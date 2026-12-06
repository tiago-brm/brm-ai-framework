from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import jwt
from pydantic import BaseModel, ConfigDict, Field

from mcp_engine.core.acoes import ContextoAcao, Previa, TipoAcao
from mcp_engine.core.executor import ExecucaoFalhou
from mcp_engine.modules import ModuleHost


class ExcluirHomologacaoArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: UUID
    digest: str = Field(pattern=r"^[0-9a-fA-F]{64}$")
    customer_ids: list[UUID] | None = Field(default=None, max_length=500)
    incluir_tabelas_por_telefone: bool = False


def tipo_excluir_homologacao(
    host: ModuleHost, abrir_provider: Callable[[ModuleHost], Any]
) -> TipoAcao:
    identidade = getattr(host.client_config, "identidade", None)
    agenda = getattr(identidade, "agenda", None)
    tenant_id = getattr(agenda, "tenant_id", None) or host.client_id

    def simular(ctx: ContextoAcao, args: dict[str, Any]) -> dict[str, Any]:
        with abrir_provider(host) as provider:
            plano = provider.simular_exclusao_homologacao(
                customer_ids=args.get("customer_ids"),
                incluir_tabelas_por_telefone=args["incluir_tabelas_por_telefone"],
                ator=ctx.ator,
                trace_id=ctx.trace_id,
            )
        if not isinstance(plano.get("digest"), str) or not isinstance(plano.get("counts"), dict):
            raise ExecucaoFalhou("A Agenda devolveu uma simulação de exclusão inválida.")
        if plano["digest"] != args["digest"]:
            raise ExecucaoFalhou(
                "O plano de exclusão mudou desde a prévia. Peça uma nova simulação no chat."
            )
        return plano

    def resumir(args: dict[str, Any]) -> str:
        return f"Excluir dados de homologação do plano {args['plan_id']}"

    def carregar(ctx: ContextoAcao, args: dict[str, Any]) -> Previa:
        plano = simular(ctx, args)
        return Previa(
            resumo="Excluir definitivamente os dados de homologação simulados pela Agenda.",
            dados={
                "plan_id": args["plan_id"],
                "contagens_por_tabela": plano["counts"],
                "valores": plano.get("amounts", {}),
                "bloqueios": plano.get("blocks", []),
                "avisos": plano.get("warnings", {}),
            },
        )

    def executar(ctx: ContextoAcao, args: dict[str, Any]) -> dict[str, Any]:
        simular(ctx, args)
        agora = datetime.now(UTC)
        claims = {
            "iss": "brm-central",
            "aud": "agenda-purge",
            "tenant_id": tenant_id,
            "plan_id": args["plan_id"],
            "digest": args["digest"],
            "acao_id": ctx.acao_id,
            "confirmado_por": ctx.ator,
            "metodo": "pin",
            "jti": uuid4().hex,
            "iat": int(agora.timestamp()),
            "exp": int((agora + timedelta(minutes=5)).timestamp()),
        }
        try:
            token = jwt.encode(
                claims, host.secrets.get("agenda_purge_signing_key"), algorithm="EdDSA"
            )
        except Exception:
            raise ExecucaoFalhou(
                "A chave de assinatura da exclusão de homologação é inválida."
            ) from None
        with abrir_provider(host) as provider:
            resultado = provider.excluir_homologacao(
                args["plan_id"], token, ator=ctx.ator, trace_id=ctx.trace_id
            )
        contagens = resultado.get("counts", {})
        return {
            "resumo": "Dados de homologação excluídos na Agenda.",
            "plan_id": args["plan_id"],
            "contagens_por_tabela": contagens if isinstance(contagens, dict) else {},
        }

    return TipoAcao(
        nome="excluir_homologacao",
        titulo="Excluir dados de homologação",
        descricao="Exclui definitivamente os registros de teste simulados pela Agenda.",
        esquema=ExcluirHomologacaoArgs,
        resumir=resumir,
        carregar=carregar,
        executar=executar,
        validade_min=10,
        papel_minimo="super_admin",
        papel_liberacao="super_admin",
    )
