"""API REST da Central de Ações (spec 035), consumida pela página `/acao/<id>`.

Toda rota exige identidade (o middleware de `http_app` já recusa anônimo) e audita. Erros
saem como `{"detail": {"motivo": ..., ...}}` com o código HTTP da recusa.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, File, HTTPException, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel, Field

from mcp_engine.core.acoes import AcaoErro
from mcp_engine.core.atributos_usuario import (
    PIN_BLOQUEADO,
    PIN_INCORRETO,
    PIN_NAO_DEFINIDO,
    PinInvalido,
)
from mcp_engine.core.cofre_cliente import CofreIndisponivel
from mcp_engine.core.documentos import DocumentoErro, IntegridadeViolada
from mcp_engine.core.identidade import get_identidade
from mcp_engine.core.marca_cliente import MarcaClienteStore, MarcaInvalida
from mcp_engine.core.operacoes import RANK
from mcp_engine.modules import ConexaoEditavel

if TYPE_CHECKING:
    from mcp_engine.core.mcp_server import BRMEngine


class CampoPreenchido(BaseModel):
    item: int = 0
    nome: str = Field(max_length=64)
    valor: str = Field(max_length=500)


class ConfirmarRequest(BaseModel):
    pin: str = Field(max_length=16)
    campos: list[CampoPreenchido] = Field(default_factory=list, max_length=50)


class CamposRequest(BaseModel):
    pin: str = Field(max_length=16)
    campos: list[CampoPreenchido] = Field(min_length=1, max_length=50)


class DefinirPinRequest(BaseModel):
    pin_novo: str = Field(max_length=16)
    pin_atual: str | None = Field(default=None, max_length=16)


class UnidadesRequest(BaseModel):
    unidades: list[str] = Field(max_length=50)


class NomeMarcaRequest(BaseModel):
    nome_exibicao: str | None = Field(default=None, max_length=120)


class ConexaoRequest(BaseModel):
    valor: str = Field(min_length=1, max_length=4096)
    pin: str = Field(max_length=16)


def _erro(exc: AcaoErro) -> HTTPException:
    return HTTPException(exc.status, {"motivo": exc.motivo, **exc.extra})


def _gestor() -> None:
    if RANK.get(get_identidade().perfil.role.value, -1) < RANK["admin"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, {"motivo": "Restrito ao gestor."})


def _papel_suficiente(conexao: ConexaoEditavel) -> bool:
    return RANK.get(get_identidade().perfil.role.value, -1) >= RANK.get(conexao.papel_minimo, 99)


def build_acoes_router(engine: BRMEngine) -> APIRouter:
    router = APIRouter()
    central = engine.acoes
    marca = MarcaClienteStore(engine._data_root, engine.client_id)

    def auditar(evento: str, ok: bool, **detalhes: Any) -> None:
        engine.auditar_evento(evento, ok, detalhes)

    def conexoes() -> dict[str, ConexaoEditavel]:
        declaradas: dict[str, ConexaoEditavel] = {}
        for modulo in engine._modules.values():
            for conexao in modulo.conexoes_editaveis():
                if conexao.tipo not in {"secret", "url", "email_list"}:
                    raise RuntimeError("tipo de conexão inválido")
                if conexao.nome in declaradas:
                    raise RuntimeError("conexão duplicada")
                declaradas[conexao.nome] = conexao
        return declaradas

    def conferir_pin(pin: str) -> None:
        ident = get_identidade()
        resultado = central.atributos.verificar_pin(ident.provedor, ident.id, pin)
        if resultado.ok:
            return
        auditar("conexao:pin_recusado", False)
        if resultado.status == PIN_NAO_DEFINIDO:
            raise HTTPException(428, {"motivo": "Defina seu PIN antes de alterar conexões."})
        if resultado.status == PIN_BLOQUEADO:
            raise HTTPException(423, {"motivo": "PIN bloqueado por tentativas erradas."})
        assert resultado.status == PIN_INCORRETO
        raise HTTPException(
            401,
            {"motivo": "PIN incorreto.", "tentativas_restantes": resultado.restantes},
        )

    def cofre():
        store = engine.secrets.cofre
        assert store is not None
        return store

    @router.get("/conexoes")
    def listar_conexoes() -> dict[str, Any]:
        _gestor()
        disponivel = cofre().disponivel
        itens = []
        for conexao in conexoes().values():
            if not _papel_suficiente(conexao):
                continue
            try:
                valor = engine.secrets.get_do_cliente(conexao.nome)
            except Exception:
                valor = None
            configurado = valor is not None
            exibicao = None
            if configurado and conexao.tipo == "secret":
                exibicao = "••••" + valor[-4:]
            elif configurado:
                exibicao = valor
            itens.append(
                {
                    "nome": conexao.nome,
                    "rotulo": conexao.rotulo,
                    "tipo": conexao.tipo,
                    "dica": conexao.dica,
                    "configurado": configurado,
                    "valor": exibicao,
                    "editavel": disponivel,
                }
            )
        return {"cofre_disponivel": disponivel, "conexoes": itens}

    @router.put("/conexoes/{nome}")
    def salvar_conexao(nome: str, payload: ConexaoRequest) -> dict[str, bool]:
        _gestor()
        conexao = conexoes().get(nome)
        if conexao is None or not _papel_suficiente(conexao):
            raise HTTPException(404, {"motivo": "Conexão não encontrada."})
        conferir_pin(payload.pin)
        try:
            cofre().salvar(nome, payload.valor.strip())
        except CofreIndisponivel as exc:
            raise HTTPException(
                503, {"motivo": "Cofre indisponível: configure BRM_CHAVE_MESTRA."}
            ) from exc
        auditar("conexao:atualizada", True, conexao=nome, por=get_identidade().perfil.identity)
        return {"configurado": True}

    @router.delete("/conexoes/{nome}")
    def remover_conexao(nome: str, payload: ConexaoRequest) -> dict[str, bool]:
        _gestor()
        conexao = conexoes().get(nome)
        if conexao is None or not _papel_suficiente(conexao):
            raise HTTPException(404, {"motivo": "Conexão não encontrada."})
        conferir_pin(payload.pin)
        try:
            removida = cofre().remover(nome)
        except CofreIndisponivel as exc:
            raise HTTPException(
                503, {"motivo": "Cofre indisponível: configure BRM_CHAVE_MESTRA."}
            ) from exc
        auditar("conexao:removida", True, conexao=nome, por=get_identidade().perfil.identity)
        return {"removida": removida}

    @router.get("/eu")
    def eu() -> dict[str, Any]:
        ident = get_identidade()
        return {
            **ident.publica(),
            "nome": central.atributos.nome(ident.provedor, ident.id),
            "pin_definido": central.atributos.pin_definido(ident.provedor, ident.id),
            "unidades": central.atributos.unidades(ident.provedor, ident.id),
        }

    @router.put("/eu/pin")
    def definir_pin(payload: DefinirPinRequest) -> dict[str, Any]:
        ident = get_identidade()
        auditar("pin:definindo", True, pessoa=ident.perfil.identity, provedor=ident.provedor)
        try:
            resultado = central.atributos.definir_pin(
                ident.provedor,
                ident.id,
                payload.pin_novo,
                por=ident.perfil.identity,
                atual=payload.pin_atual,
            )
        except PinInvalido as exc:
            raise HTTPException(422, {"motivo": str(exc)}) from None
        if not resultado.ok:
            auditar("pin:troca_negada", False, motivo=resultado.status)
            codigo = 423 if resultado.status == PIN_BLOQUEADO else 401
            raise HTTPException(codigo, {"motivo": "PIN atual incorreto ou bloqueado."})
        auditar("pin:definido", True, pessoa=ident.perfil.identity, provedor=ident.provedor)
        return {"pin_definido": True}

    @router.get("/pessoas")
    def pessoas() -> dict[str, Any]:
        _gestor()
        lista = [
            {
                "usuario_id": u.identity,
                "provedor": "local",
                "nome": central.atributos.nome("local", u.identity),
                "papel": u.role.value,
                "pin_definido": central.atributos.pin_definido("local", u.identity),
            }
            for u in engine.user_store.list_users()
            if u.identity != "anonymous"
        ]
        return {"total": len(lista), "pessoas": lista}

    @router.delete("/usuarios/{provedor}/{usuario_id}/pin")
    def redefinir_pin(provedor: str, usuario_id: str) -> dict[str, Any]:
        _gestor()
        ident = get_identidade()
        if (provedor, usuario_id) == (ident.provedor, ident.id):
            raise HTTPException(403, {"motivo": "Troque o próprio PIN informando o atual."})
        auditar("pin:redefinindo", True, provedor=provedor, usuario_id=usuario_id)
        if not central.atributos.redefinir_pin(provedor, usuario_id, por=ident.perfil.identity):
            raise HTTPException(404, {"motivo": "Pessoa sem PIN definido."})
        auditar("pin:redefinido", True, provedor=provedor, usuario_id=usuario_id)
        return {"pin_definido": False}

    @router.put("/usuarios/{provedor}/{usuario_id}/unidades")
    def definir_unidades(provedor: str, usuario_id: str, payload: UnidadesRequest) -> dict:
        _gestor()
        ident = get_identidade()
        auditar("unidades:definindo", True, provedor=provedor, usuario_id=usuario_id)
        central.atributos.definir_unidades(
            provedor, usuario_id, payload.unidades, por=ident.perfil.identity
        )
        auditar("unidades:definidas", True, provedor=provedor, usuario_id=usuario_id)
        return {"unidades": central.atributos.unidades(provedor, usuario_id)}

    @router.get("/marca")
    def marca_atual() -> dict[str, str | bool | None]:
        _gestor()
        return marca.ler()

    @router.put("/marca/nome")
    def definir_nome_marca(payload: NomeMarcaRequest) -> dict[str, str | bool | None]:
        _gestor()
        auditar("marca:nome_atualizando", True)
        resultado = marca.definir_nome(payload.nome_exibicao)
        auditar("marca:nome_atualizado", True)
        return resultado

    @router.post("/marca/logo/{variante}")
    def enviar_logo_marca(
        variante: str, arquivo: UploadFile = File(...)
    ) -> dict[str, str | bool | None]:
        _gestor()
        conteudo = arquivo.file.read(1_048_577)
        try:
            resultado = marca.salvar_logo(variante, conteudo)
        except MarcaInvalida as exc:
            auditar("marca:logo_recusado", False, variante=variante, motivo=str(exc))
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY, {"motivo": str(exc)}
            ) from None
        auditar("marca:logo_atualizado", True, variante=variante)
        return resultado

    @router.delete("/marca/logo/{variante}")
    def remover_logo_marca(variante: str) -> dict[str, str | bool | None]:
        _gestor()
        try:
            resultado = marca.remover_logo(variante)
        except MarcaInvalida as exc:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY, {"motivo": str(exc)}
            ) from None
        auditar("marca:logo_removido", True, variante=variante)
        return resultado

    @router.get("/acoes/{acao_id}")
    def abrir(acao_id: str) -> dict[str, Any]:
        try:
            return central.abrir(get_identidade(), acao_id)
        except AcaoErro as exc:
            raise _erro(exc) from None

    @router.post("/acoes/{acao_id}/campos")
    def gravar_campos(acao_id: str, payload: CamposRequest) -> dict[str, Any]:
        try:
            return central.gravar_campos(
                get_identidade(), acao_id, payload.pin, [c.model_dump() for c in payload.campos]
            )
        except AcaoErro as exc:
            raise _erro(exc) from None

    @router.post("/acoes/{acao_id}/comprovante")
    def receber_comprovante(acao_id: str, arquivo: UploadFile = File(...)) -> dict[str, Any]:
        conteudo = arquivo.file.read(8 * 1024 * 1024 + 1)
        try:
            return central.receber_arquivo(
                get_identidade(), acao_id, conteudo, arquivo.filename or "comprovante"
            )
        except AcaoErro as exc:
            raise _erro(exc) from None

    @router.post("/acoes/{acao_id}/confirmar")
    def confirmar(acao_id: str, payload: ConfirmarRequest) -> dict[str, Any]:
        try:
            return central.confirmar(
                get_identidade(), acao_id, payload.pin, [c.model_dump() for c in payload.campos]
            )
        except AcaoErro as exc:
            raise _erro(exc) from None

    @router.post("/acoes/{acao_id}/liberar")
    def liberar(acao_id: str, payload: ConfirmarRequest) -> dict[str, Any]:
        try:
            return central.liberar(
                get_identidade(), acao_id, payload.pin, [c.model_dump() for c in payload.campos]
            )
        except AcaoErro as exc:
            raise _erro(exc) from None

    @router.post("/acoes/{acao_id}/cancelar")
    def cancelar(acao_id: str) -> dict[str, Any]:
        try:
            return central.cancelar(get_identidade(), acao_id)
        except AcaoErro as exc:
            raise _erro(exc) from None

    @router.get("/pagamentos-lancados")
    def pagamentos_lancados() -> dict[str, Any]:
        try:
            return {"pagamentos": central.pagamentos_lancados(get_identidade())}
        except AcaoErro as exc:
            raise _erro(exc) from None

    def _documento_autorizado(documento_id: str) -> Any:
        ident = get_identidade()
        doc = engine.documentos.store.obter(documento_id)
        if doc is None:
            raise HTTPException(404, {"motivo": "Documento não encontrado."})
        gestor = RANK.get(ident.perfil.role.value, -1) >= RANK["admin"]
        if doc.emitido_por != ident.perfil.identity and not gestor:
            auditar("documento:acesso_negado", False, documento_id=documento_id)
            raise HTTPException(404, {"motivo": "Documento não encontrado."})
        return doc

    @router.get("/documentos/{documento_id}")
    def documento(documento_id: str) -> dict[str, Any]:
        return _documento_autorizado(documento_id).publico()

    @router.get("/documentos/{documento_id}/pdf")
    def documento_pdf(documento_id: str) -> Response:
        doc = _documento_autorizado(documento_id)
        try:
            conteudo = engine.documentos.store.ler_pdf(doc.id)
        except IntegridadeViolada:
            auditar("documento:integridade_violada", False, documento_id=doc.id)
            raise HTTPException(500, {"motivo": "O arquivo não confere com o hash."}) from None
        except (DocumentoErro, OSError):
            raise HTTPException(404, {"motivo": "Arquivo do documento indisponível."}) from None
        auditar("documento:baixado", True, documento_id=doc.id, sha256=doc.sha256)
        return Response(
            conteudo,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{doc.modelo_id}-{doc.id}.pdf"',
                "Cache-Control": "no-store",
                "X-Content-SHA256": doc.sha256,
            },
        )

    return router
