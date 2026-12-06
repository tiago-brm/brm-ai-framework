# 039: Leitura de comprovante de pagamento

Status: implementada (2026-12-05). Leitura testada só com comprovantes fictícios: 6 casos como esperado, cerca de US$ 0,0005 por leitura.

## Objetivo

A secretária lança um pagamento a partir do comprovante que o paciente envia (Pix, cartão de débito ou de crédito). A IA lê o arquivo, a secretária confere e confirma com o PIN, a Agenda registra e dá baixa. O recibo emitido pela clínica (spec 035) é outra funcionalidade e continua como está.

## Decisões do dono

- O anexo é feito na página da Central, não no chat.
- A própria secretária faz o lançamento. O gerente não confere antes: é apenas avisado.
- Vale também para o pagamento lançado pelo chat (`agenda.registrar_pagamento`).

## Fluxo

1. No chat: pedir para lançar um comprovante (paciente opcional). O chat devolve o link da Central.
2. Na Central: anexar JPG, PNG ou PDF (até 8 MB, tipo conferido pelo conteúdo).
3. O servidor extrai: valor, data e hora, forma, pagador, favorecido (nome e documento ou chave), código da transação, situação (efetivado ou agendado).
4. A secretária confere, informa o paciente e confirma com o PIN. Pode corrigir valor e data; a correção é marcada no aviso ao gerente.
5. Registro em `POST /api/v1/clinic/payments`. A Agenda confirma na hora (origem `MANUAL`); excedente vira crédito.

## Travas

- Arquivo não legível, sem valor ou sem data: recusado.
- Data futura ou transação apenas agendada: recusado.
- Favorecido fora da lista aprovada da clínica: recusado. Se o comprovante mostra CNPJ, vale o CNPJ; sem CNPJ, vale o nome. Sem lista configurada: recusado.
- Duplicidade: mesmo arquivo (sha256) ou mesmo código de transação já lançados. O código também compõe a `external_ref` (no cartão, junto com a data, porque o NSU se repete).
- O texto dentro da imagem é dado, nunca instrução. A leitura não tem ferramentas e a saída é um esquema fixo, validado em código.

## Extrator

Interface única, com duas implementações:

- **Simulada**, usada quando o cliente não tem chave configurada ou nos testes. A tela deve dizer que a leitura é simulada, e a leitura simulada nunca grava em Agenda real.
- **Visão por IA** pelo OpenRouter (`anthropic/claude-haiku-5.5`, definido em `comprovantes_pagamento.modelo_leitura`). Decisão de 2026-12-05: conta OpenRouter da BRM com **uma chave exclusiva por cliente** (`BRM_SECRET_<CLIENTE>_OPENROUTER_API_KEY`), com limite de gasto, sem queda para chave global; o consumo é repassado na manutenção. O pedido exige provedor que não colete os dados (`data_collection: deny`) e a telemetria do Agno fica desligada.

## Aviso ao gerente

Lista na Central (só gestor) com os pagamentos lançados: quando, quem lançou, paciente, valor, forma, origem (comprovante ou chat). Marcas: valor ou data corrigidos, valor diferente do saldo do paciente. E-mail ao gestor na seção abaixo; sem WhatsApp. Limite: hoje a lista aparece no rodapé de qualquer página da Central aberta por um gestor; não há aviso ativo.

## E-mail ao gestor (decisão de 2026-12-05, implementada)

- **A cada comprovante lido:** um e-mail com valor, forma, quem anexou, iniciais do paciente (se informado) e o resultado da leitura (apto a lançar ou recusado, com o motivo).
- **Resumo diário:** os pagamentos lançados no dia (comprovante e chat), com as marcas de correção e de valor diferente do saldo. Dia sem lançamento não gera e-mail. Fuso e horário na configuração do cliente (Campo Grande).
- Sem documento, dados bancários, imagem nem nome completo do paciente no e-mail.
- Destinatários no cofre de segredos do cliente, nunca na configuração versionada.
- Falha de envio não impede a leitura nem o lançamento, e é registrada na auditoria sem dados pessoais. O resumo não é enviado duas vezes no mesmo dia.
- Testes não enviam e-mail real.

Operação: destinatários no segredo `avisos_email_destinatarios` do cliente (separados por vírgula, sem queda para segredo global); horário e fuso em `comprovantes_pagamento.horario_resumo_diario` (padrão 19:00) e `comprovantes_pagamento.fuso` (padrão America/Campo_Grande). `BRM_ROTINAS=off` desliga o resumo.

Limites: o resumo só roda no servidor HTTP; lançamento feito depois do horário não entra em nenhum resumo; o dia é marcado antes do envio, então falha de envio não é repetida; aviso de leitura na fila se perde se o processo for morto; leitura simulada leva uma linha dizendo que os dados são fictícios.

## Dados e privacidade

- O arquivo fica na pasta de dados do cliente, nunca no vault nem no git.
- O resumo que volta ao chat tem só valor, forma e paciente. Documento e dados bancários do pagador não vão ao chat nem à auditoria.
- Com o extrator por IA, a imagem é enviada ao OpenRouter e ao provedor do modelo (Anthropic). A clínica precisa saber e concordar antes do uso real.
- Testes usam apenas comprovantes fictícios.

## Fora desta entrega

Conciliação com extrato bancário, retenção e descarte dos arquivos (a definir).

## Limite conhecido

Um comprovante não prova que o dinheiro entrou. Sem conferência prévia do gerente, a proteção contra falsificação é posterior: o aviso e a conferência com o extrato.
