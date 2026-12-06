"""Entry point remoto (SSE e Streamable HTTP via FastAPI) do BRM Engine.

--- Modo SSE/HTTP (remoto) -------------------------------------------------
Ao contrário do modo stdio (mcp_engine/core/mcp_server.py::main — um
processo, um usuário, identidade lida uma vez do ambiente), aqui um único
processo atende N conexões concorrentes, cada uma potencialmente de um
usuário diferente. Por isso a identidade é resolvida A CADA REQUEST, pelo
middleware abaixo, nunca uma vez só no import do módulo.

A conexão MCP pode usar `GET /sse` com mensagens em `/messages/`, ou
`/mcp` pelo transporte Streamable HTTP. A identidade é resolvida em toda
requisição e, ao abrir uma sessão Streamable, é herdada pela tarefa do
servidor da sessão.

Como rodar:
    CLIENT_ID=example CONFIG_ROOT=clients DATA_ROOT=data \\
        uv run uvicorn mcp_engine.core.http_app:app --host 0.0.0.0 --port 8000

Como autenticar (na conexão inicial; usuários e tokens vêm do
`SQLUserStore` do cliente — clients/<cliente>/config/users.db, ver
mcp_engine/core/user_store.py — popular com
`uv run python -m mcp_engine.core.user_store`):
    curl -N -H "Authorization: Bearer admin-token-demo" \\
        http://localhost:8000/sse
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken
from mcp.server.transport_security import TransportSecuritySettings
from starlette.routing import Match, Route

from mcp_engine.core.acoes_router import build_acoes_router
from mcp_engine.core.api_router import build_api_router
from mcp_engine.core.auth import (
    ANONYMOUS_PROFILE,
    current_user_var,
    set_current_user,
    trace_id_var,
)
from mcp_engine.core.health import tudo_ok, verificar_integridade
from mcp_engine.core.identidade import identidade_var, set_identidade
from mcp_engine.core.marca_cliente import MarcaClienteStore, MarcaInvalida
from mcp_engine.core.mcp_server import BRMEngine, build_server

logger = logging.getLogger(__name__)


def _transport_security() -> TransportSecuritySettings:
    origin = os.getenv("BRM_PUBLIC_ORIGIN", "").strip().rstrip("/")
    if not origin:
        return TransportSecuritySettings(
            allowed_hosts=[
                "localhost",
                "localhost:*",
                "127.0.0.1",
                "127.0.0.1:*",
                "[::1]",
                "[::1]:*",
            ],
            allowed_origins=[
                "http://localhost",
                "http://localhost:*",
                "http://127.0.0.1",
                "http://127.0.0.1:*",
                "http://[::1]",
                "http://[::1]:*",
            ],
        )
    from urllib.parse import urlsplit

    parsed = urlsplit(origin)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.path not in {"", "/"}:
        raise ValueError("BRM_PUBLIC_ORIGIN deve ser uma origem HTTP(S), sem caminho")
    return TransportSecuritySettings(allowed_hosts=[parsed.netloc], allowed_origins=[origin])


def create_app(engine: BRMEngine | None = None) -> FastAPI:
    engine = engine or BRMEngine(
        client_id=os.getenv("CLIENT_ID", "example"),
        config_root=Path(os.getenv("CONFIG_ROOT", "clients")),
        data_root=Path(os.getenv("DATA_ROOT", "data")),
    )
    # build_server() é a mesma função usada pelo modo stdio — único ponto de
    # registro de tools para os dois transportes (ver spec 010).
    mcp_server = build_server(
        engine,
        streamable_http_path="/mcp",
        transport_security=_transport_security(),
    )
    streamable_app = mcp_server.streamable_http_app()
    marca = MarcaClienteStore(engine._data_root, engine.client_id)

    async def rodar_rotinas(parar: asyncio.Event) -> None:
        while not parar.is_set():
            for nome, rotina in engine.extensoes.rotinas.items():
                try:
                    await asyncio.to_thread(rotina)
                except Exception:
                    logger.exception("falha na rotina %s", nome)
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(parar.wait(), timeout=60)

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI):
        parar = asyncio.Event()
        agendador = None
        if engine.gatilhos.habilitado and os.getenv("BRM_GATILHOS", "on").lower() != "off":
            agendador = asyncio.create_task(engine.gatilhos.rodar(parar=parar))
        rotinas = None
        if engine.extensoes.rotinas and os.getenv("BRM_ROTINAS", "on").lower() != "off":
            rotinas = asyncio.create_task(rodar_rotinas(parar))
        async with mcp_server.session_manager.run():
            try:
                yield
            finally:
                parar.set()
                if agendador is not None:
                    await agendador
                if rotinas is not None:
                    await rotinas

    # Aquece o índice do vault no startup: a primeira indexação carrega o modelo
    # de embeddings e, sem isso, o primeiro pedido do painel demora vários segundos.
    try:
        engine._vault_provider.reindex(engine.client_id)
    except Exception:
        pass

    app = FastAPI(title="BRM Engine (remoto)", lifespan=lifespan)
    app.state.mcp_server = mcp_server

    @app.middleware("http")
    async def identity_middleware(request: Request, call_next):
        # Única linha de todo o app ciente de "HTTP" — resolve o perfil do
        # header desta requisição (consultando o SQLUserStore do cliente,
        # engine.user_store) e o disponibiliza via get_current_user() para
        # o resto do código (RBACFastMCP, tools, rotas /api), que não sabe e
        # não precisa saber que a identidade veio de um header.
        # O resolvedor tenta os provedores do cliente (spec 035): token local e/ou JWT do
        # produto. Credencial recusada é auditada e tratada como anônima.
        trace_token = trace_id_var.set(uuid.uuid4().hex)
        try:
            identidade = engine.identidade.resolver(request.headers.get("authorization"))
            open_request = (
                request.method == "OPTIONS"
                or request.url.path
                in {
                    "/health",
                    "/api/brand",
                    "/api/brand/logo/light",
                    "/api/brand/logo/dark",
                }
                or _arquivo_do_painel(request.method, request.url.path)
            )
            if identidade is None and not open_request:
                return JSONResponse({"detail": "credencial ausente ou inválida"}, status_code=401)
            token = set_current_user(identidade.perfil if identidade else ANONYMOUS_PROFILE)
            ident_token = set_identidade(identidade) if identidade else None
            if identidade is not None and request.url.path == "/mcp":
                request.scope["user"] = AuthenticatedUser(
                    AccessToken(
                        token=identidade.id,
                        client_id=identidade.provedor,
                        subject=identidade.perfil.identity,
                        scopes=[],
                    )
                )
            try:
                return await call_next(request)
            finally:
                if ident_token is not None:
                    identidade_var.reset(ident_token)
                current_user_var.reset(token)
        finally:
            trace_id_var.reset(trace_token)

    # Dashboard React/Vite roda em outra origem (localhost:5173 em dev) e
    # autentica com o mesmo Bearer token do SQLUserStore — não há cookie/
    # sessão pra CSRF proteger. As origens permitidas vêm da configuração do
    # cliente (`cors_origins`); `*` só com `cors_permitir_qualquer: true`.
    # Registrado depois da identidade para ficar por fora: a resposta 401 também leva os
    # cabeçalhos de CORS e o navegador mostra o erro real em vez de "bloqueado por CORS".
    if engine.cors_permitir_qualquer:
        logger.warning("CORS aberto a qualquer origem (cors_permitir_qualquer: true)")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"] if engine.cors_permitir_qualquer else list(engine.cors_origins),
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # /api/* é a superfície REST do painel super_admin (dashboard React) —
    # ver mcp_engine/core/api_router.py. Precisa ser incluída ANTES do
    # mount("/", ...) abaixo: o mount captura qualquer path que não tenha
    # casado com uma rota anterior, então uma rota /api registrada depois
    # nunca seria alcançada.
    @app.get("/health")
    async def health():
        diretorios = [
            engine._data_root / engine.client_id,
            engine.user_store.db_path.parent,
        ]
        resultado = await asyncio.to_thread(verificar_integridade, diretorios)
        modulos = await asyncio.to_thread(engine.verificar_saude_modulos)
        if not tudo_ok(resultado) or not all(m["ok"] for m in modulos.values()):
            corpo = {"status": "degraded", "bancos": resultado}
            if modulos:
                corpo["modulos"] = modulos
            return JSONResponse(corpo, status_code=503)
        return {"status": "ok"}

    @app.get("/api/brand")
    def public_brand() -> dict[str, str | bool | None]:
        dados = marca.ler()
        return {
            **dados,
            "logo_light_url": "/api/brand/logo/light" if dados["logo_light"] else None,
            "logo_dark_url": "/api/brand/logo/dark" if dados["logo_dark"] else None,
        }

    @app.get("/api/brand/logo/{variante}")
    def public_brand_logo(variante: str) -> Response:
        try:
            logo = marca.logo(variante)
        except MarcaInvalida as exc:
            raise HTTPException(404, "logo não encontrado") from exc
        if logo is None:
            raise HTTPException(404, "logo não encontrado")
        conteudo, media_type = logo
        return Response(
            conteudo,
            media_type=media_type,
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )

    app.include_router(build_acoes_router(engine), prefix="/api/central")
    app.include_router(build_api_router(engine, mcp_server), prefix="/api")

    app.router.routes.extend(streamable_app.routes)
    _servir_painel(app)
    app.mount("/", mcp_server.sse_app())
    return app


_PREFIXOS_RESERVADOS = ("/api", "/mcp", "/sse", "/messages", "/health")


def _reservado(caminho: str) -> bool:
    return any(caminho == p or caminho.startswith(p + "/") for p in _PREFIXOS_RESERVADOS)


def _arquivo_do_painel(metodo: str, caminho: str) -> bool:
    pasta = os.getenv("BRM_DASHBOARD_DIR", "").strip()
    return bool(pasta) and metodo in {"GET", "HEAD"} and not _reservado(caminho)


class _RotaPainel(Route):
    def matches(self, scope):
        if scope.get("type") == "http" and _reservado(scope.get("path", "")):
            return Match.NONE, {}
        return super().matches(scope)


def _servir_painel(app: FastAPI) -> None:
    pasta = os.getenv("BRM_DASHBOARD_DIR", "").strip()
    if not pasta or not Path(pasta).is_dir():
        return
    raiz = Path(pasta).resolve()

    async def painel(request: Request) -> Response:
        pedido = request.path_params.get("caminho", "")
        alvo = (raiz / pedido).resolve()
        if pedido and alvo.is_file() and alvo.is_relative_to(raiz):
            cabecalhos = (
                {"Cache-Control": "public, max-age=31536000, immutable"}
                if pedido.startswith("assets/")
                else {}
            )
            return FileResponse(alvo, headers=cabecalhos)
        return FileResponse(raiz / "index.html", headers={"Cache-Control": "no-store"})

    app.router.routes.append(_RotaPainel("/{caminho:path}", painel, methods=["GET", "HEAD"]))


# Alvo padrão para `uvicorn mcp_engine.core.http_app:app`.
app = create_app()
