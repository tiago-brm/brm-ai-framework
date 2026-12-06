# Matriz de permissões da clínica (o que exige autorização e o que não)

Para rever depois. Cobre o cliente `clinica-piloto`. Atualizado em 2026-11-06.

## Modelo atual (decisão de 2026-11-06)

O chat do Claude usa **uma conta única de canal, com papel `viewer`**. As pessoas (secretaria,
gestor) só se identificam na **página da Central de Ações**, pelo link, e confirmam com **PIN**.

**O chat faz sem a Central apenas duas coisas:** agendar paciente e ver as sessões do dia. **Todo o
resto passa pela Central de Ações** (link, identificação da pessoa e PIN).

A lista livre fica em `client_config.yaml`, na chave `tools_livres_do_viewer`. Na subida do motor,
toda tool fora dessa lista é negada ao viewer (o administrador mantém o acesso). Uma tool nova
nasce negada ao chat até entrar na lista.

## Lista livre do chat

| Tool | Para que serve | Observação |
|---|---|---|
| `agenda_sessoes` | Ver as sessões de um dia (`dia`) ou de um período | A conta do chat vê só totais por dia, serviço e profissional. Nomes e valores não aparecem. |
| `agendar_paciente` | Agendar uma sessão | Paciente, serviço e profissional precisam existir na Agenda; horário futuro; conflito de horário e regra de unidade são recusados pela Agenda. Repetir o mesmo pedido não duplica. |
| `criar_acao`, `criar_lote_acoes` | Preparar um pedido que vai para a Central | Só cria o link; nada executa até a pessoa confirmar. |
| `status_da_acao`, `tipos_de_acao` | Acompanhar o pedido e ver os tipos disponíveis | Sem dado sensível. |

## Tudo o mais passa pela Central

O chat chega às demais skills pela ação genérica `nucleo.executar_skill` (A0 a A3, com as regras
duras e a liberação do gestor quando a skill exige) ou por ações específicas:

| Ação da Central | Quem pode abrir | Observação |
|---|---|---|
| `nucleo.executar_skill` | Qualquer perfil | Executa qualquer skill habilitada da clínica, com a identidade de quem confirmou. As regras duras valem. |
| `agenda.atualizar_status_sessao` | Qualquer perfil | Cancelar exige liberação do gestor e motivo. |
| `agenda.emitir_contrato_sessao` | Qualquer perfil | Modelo precisa estar aprovado pelo gestor. |
| `agenda.registrar_pagamento` | Qualquer perfil | Baixa na hora se o valor bate com o saldo; senão fica aguardando a gerência. |
| `agenda.emitir_recibo_pagamento` | Qualquer perfil | PDF do recibo a partir do modelo aprovado. CPF mascarado. |
| `agenda.confirmar_pagamento` | **Só admin** | Dá baixa em pagamento que aguardava conferência. |
| `agenda.isentar_cobranca` | **Só admin** | Só falta ou cancelamento tardio, com motivo; pagamento já feito vira crédito e não gera repasse. |
| `agenda.definir_crp_profissional` | **Só admin** | Grava o CRP no cadastro do profissional. |
| `agenda.definir_corte_bonus_indicacao` | **Só admin** | Data de corte do bônus de indicação. |
| `agenda.definir_aptidao_bonus_indicacao` | **Só admin** | Aptidão de cada profissional ao bônus. |
| `agenda.consultar_bonus_indicacao` | **Só admin** | Leitura protegida: o dado só aparece na página. |
| `financeiro.consulta_restrita` | **Só admin** | Leitura protegida: repasse, faturamento, resultado e relatórios só na página. |

Na Central, o resultado completo de uma skill aparece só na página, depois do PIN. O chat recebe
apenas o resumo.

## Negado ao chat (conta viewer)

- `call_skill` (executaria qualquer skill sem passar pela Central) e todas as skills como tools:
  `consultar_financeiro`, `listar_pendencias`, `agenda_clientes`, `agenda_servicos`,
  `agenda_contratos_pendentes`, `agenda_sessoes_sem_pagamento`, `sincronizar_agenda`,
  `registrar_despesa`, `registrar_falta`, `registrar_pacote`, `resolver_pendencia`,
  `anexar_comprovante`, `atualizar_status_nf`, `estornar_lancamento`, `fechar_mes`,
  `reabrir_mes`, `agenda_recibo_pagamento`.
- Segundo cérebro: `vault_search`, `vault_list_notes`, `vault_get_related`, `vault_add_note`,
  `vault_interpret_and_propose`, `vault_generate_document`, `vault_list_drafts`,
  `vault_promote_draft`, `vault_promote_document`, `memoria_*`, `config_*`, `documento_modelos`,
  `documento_aprovar_modelo`, `gerar_relatorio_mensal`.
- Operações e auditoria: `confirmar_operacao`, `cancelar_operacao`, `listar_operacoes`,
  `query_audit_log`, `consultar_dados`.
- Administração (já era só do administrador): `criar_usuario`, `listar_usuarios`,
  `atualizar_permissao`, `atualizar_perfil_usuario`, `rotacionar_token`, `deletar_banco`,
  `aprovar_operacao`, `rejeitar_operacao`.

## Regras duras que continuam valendo

Comissão, repasse, faturamento, relatórios e bônus de indicação são só do administrador
(`comissao-so-admin`, `bonus-indicacao-so-admin`, `faturamento-so-admin`, `planilha-so-admin`),
mais as travas no código do ledger e do núcleo. Notas financeiras do vault só aparecem para o
administrador (`vault_access.yaml`).

## Para decidir depois

1. **Sessões do dia sem nome de paciente:** a conta do chat só recebe totais. Mostrar horário,
   serviço e profissional (sem nome nem valor) exigiria uma versão própria da consulta.
2. **Rota de agendamento da Agenda:** `agendar_paciente` usa `POST /api/v1/clinic/appointments`
   (criação do pedido G9 da spec 032), que só funciona depois do deploy do Worker. A rota não
   dispara a notificação de novo agendamento.
3. **Unidade:** quando o profissional atende em uma única unidade, a Agenda a usa; com mais de uma,
   exige `unidade_id`, e o chat não conhece os ids das unidades.
4. **Gatilhos (automações):** não foram revisados. Quem recebe relatório automático com dado
   financeiro também deve ser administrador.
5. **Dado no momento de abrir o link:** nas leituras protegidas os números aparecem na página assim
   que o administrador se identifica; o PIN vem na confirmação.

## Onde está cada controle

| Controle | Arquivo |
|---|---|
| Lista livre do chat | `clients/clinica-piloto/config/client_config.yaml` (`tools_livres_do_viewer`) |
| Aplicação da lista na subida | `mcp_engine/core/mcp_server.py` e `SQLUserStore.restringir_viewer` |
| Regras duras | `clients/clinica-piloto/config/rules.yaml` |
| Skills habilitadas e autonomia | `clients/clinica-piloto/config/skills.yaml` |
| Leitura de notas do vault | `clients/clinica-piloto/config/vault_access.yaml` |
| Agendar paciente | `mcp_engine/modules/agenda/agendamento.py` |
| Fábrica de leitura protegida | `mcp_engine/core/leituras.py` |

## Portal de pós-graduação

As skills `portal_*` estão liberadas diretamente para `viewer` (a conta do chat) e para
gerentes (`admin`), sem Central de Ações nem PIN. As notas em `vault/portal/` ficam negadas
no `vault_search` ao viewer; admin e super_admin podem lê-las.

Para tornar `portal_remover_aluno` restrita à gerência, retire-a de
`tools_livres_do_viewer` em `clients/clinica-piloto/config/client_config.yaml` e acrescente em
`clients/clinica-piloto/config/rules.yaml`:

```yaml
- id: portal-remover-aluno-so-gerente
  description: Remoção de aluno do portal é restrita à gerência.
  condition:
    and:
    - ==: [{var: skill_name}, portal_remover_aluno]
    - ==: [{var: actor_role}, viewer]
  effect: deny
  message: Remover aluno do portal é restrito ao gestor.
  next_step: Peça ao gestor.
```

Após reiniciar o MCP, o viewer é negado. Um admin continua podendo executar diretamente e pela
Central com `nucleo.executar_skill`, `skill: portal_remover_aluno` e os argumentos da remoção.
