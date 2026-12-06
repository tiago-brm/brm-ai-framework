# 038 — Framework no Easypanel e conector remoto no Claude (spec)

**Status:** proposta (2026-12-05). Ajusta as specs 028, 033, 034 e 035.

## Contexto

A clínica não alcança o caminho pelo Claude: a Central aponta para `http://localhost:8000`, o emissor é o
de exemplo e o motor só expõe SSE.

Decisões do dono: publicar no Easypanel da BRM (proposta `assistente.brmsolutions.com.br`, DNS criado por
ele); uma conta Claude **compartilhada** da clínica, sem papel de gestão; cada pessoa se identifica na
Central; tudo começa pelo MCP. Os riscos de histórico comum e dos termos da Anthropic foram aceitos.

## Arquitetura

- Projeto `brm-assistente`, serviço Compose vindo do Git (`main`). Uma réplica (bancos SQLite).
- Peças: `engine` (imagem `runtime`), `dashboard` (nginx, painel e `/acao/<id>`), `roteador` (Caddy
  interno, sem portas no host).
- Um domínio só: `/mcp`, `/sse`, `/messages/*`, `/api/*`, `/health` (e rotas OAuth, se houver) vão para o
  `engine`; o resto para o `dashboard`. O `deploy/Caddyfile` ainda não encaminha `/mcp`.
- HTTPS do Easypanel na porta 443 (o Claude não aceita outra).
- Volumes nomeados, nunca renomear: `brm_data` (`/data`: usuários, estado, ações, PINs, documentos,
  trilha) e `brm_cliente` (`config/` e `vault/`, onde o motor também grava). A montagem atual por bind,
  com `config` somente leitura, não serve no Easypanel.
- `BRM_CHAVE_MESTRA`: valor base64 de 32 bytes gerado e guardado pelo operador do deploy; cifra as
  credenciais de integração cadastradas na tela Conexões em `/data/<cliente>/cofre_cliente.json`.
  Chave e URL da Agenda não vivem mais em variáveis do deploy. Segredos de infraestrutura (JWT, portal e
  chave pública do `age`) continuam fora do repositório e da imagem.
- Backup: `scripts/backup.sh` (cifrado com `age`), agendado e copiado para fora do servidor, com
  restauração testada antes de abrir para a clínica. RPO de 24 h.
- A imagem carrega o modelo de embeddings (limite de 2 GB): conferir se o servidor comporta.
- Painel super_admin no mesmo domínio, protegido por token. O SilverBullet não é publicado.

## Transporte e autenticação do conector

O Claude exige URL pública HTTPS e chama a partir da nuvem da Anthropic. Aceita OAuth ou chave no
cabeçalho `Authorization: Bearer` (conforme página de suporte consultada em 2026-12-05; **verificar** se a
opção de chave aparece no plano da conta e se o SSE ainda é aceito).

O SDK `mcp` 1.29.1 já oferece `streamable_http_app()`, a interface de provider OAuth com registro
dinâmico (DCR) e `TransportSecuritySettings`. Falta no nosso código:

1. Montar `/mcp` (hoje só o `sse_app()` está em `/`).
2. Rodar `session_manager.run()` no `lifespan` do FastAPI.
3. Informar `transport_security` com o domínio real; o padrão só aceita `localhost`.
4. Garantir a identidade dentro da tool: a contextvar do middleware pode não chegar à tarefa do
   gerenciador de sessões. **Verificar com teste.**
5. Para OAuth: provider com clientes e tokens em `/data`, página de login, 401 com `WWW-Authenticate`.

**Etapa 1:** chave de API com o token da conta de canal, que o motor já aceita. **Etapa 2:** OAuth com
DCR, só se a chave não servir ou quando houver uma conta por pessoa.

## Identidade

- **Conta de canal** (`canal-clinica`, `viewer`): no chat, só as tools livres (sessões do dia, agendar, e
  do portal listar, cadastrar, editar, desativar e links de aula e turma). O resto vira link `/acao/<id>`.
- **Pessoa na Central:** e-mail e senha do Agenda (rota nova `/api/central/entrar`, que repassa ao
  Supabase Auth; a chave anônima não vai ao navegador), JWT validado e PIN por ação.
- **Gerente** (ADMIN, MASTER): isenção, confirmar, rejeitar, estorno, fechamento, repasse, relatórios e
  NFS-e. **Remover** aluno, aula ou turma e **gerar link de senha**: qualquer pessoa identificada, com
  restrição a gerente possível só por configuração.
- A página da Central deixa de pedir "código de acesso" e de permitir editar o "Endereço do sistema".
- Trilha: quem pediu (canal), quem confirmou (pessoa) e o efeito, ligados pelo id da ação.

## Configuração fora da imagem

A imagem só tem código. Na primeira subida, um passo `semear` copia `clients/<cliente>/` **só se o volume
estiver vazio**. Para atualizar a configuração, `scripts/aplicar_config.py` faz backup, mostra a
diferença, copia só os arquivos versionados (config e `_modelos/`), reinicia e confere `/health`; nunca
toca em `/data` nem em notas criadas pelo uso. Código: push na `main`, backup e Deploy.

## O que fica local na clínica

O Claude da conta compartilhada e o navegador. Nada é instalado. Arquivos com dados pessoais ficam fora
do repositório e do servidor do framework. O certificado da NFS-e vai direto no emissor (spec 037).

## Teste com dados fictícios

Serviço separado `brm-assistente-teste` (`CLIENT_ID=clinica-teste`, volumes e domínio próprios) e um
tenant `[TESTE] Clínica` no Agenda, com chave própria; nomes começando por `[TESTE]`, sem CPF nem telefone
reais. O motor de teste nunca recebe a chave de produção. Um script de remoção simula por padrão e recusa
tudo que não tiver o prefixo. **Criar, gravar e remover são escritas em banco remoto: o dono autoriza
cada execução.**

## Riscos

Conta compartilhada (aceito); chave salva no conector (só poder de `viewer`, rotação pelo runbook); motor
fora do ar para chat e Central (as telas do Agenda seguem); volume perdido ou deploy que zera
configuração; mistura de dados de teste e reais.

## Em aberto

1. A conta do Claude da clínica mostra a opção de chave de API no conector? SSE ainda é aceito?
2. O papel no JWT (G16) está ativo no Agenda de produção?
3. Os domínios com caminho do Easypanel dispensam o Caddy interno?
4. Onde agendar o backup e qual o destino fora do servidor?
5. Qual o tamanho do servidor?
