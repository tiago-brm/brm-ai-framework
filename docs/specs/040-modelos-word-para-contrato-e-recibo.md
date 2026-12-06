# 040: Modelos em Word para contrato e recibo

Status: planejada, ainda não iniciada (registrada em 2026-12-05).

## Objetivo

A clínica já tem o próprio contrato, com timbrado e logo. O sistema passa a preencher esse documento Word, com variáveis, e a gerar o PDF. Vale também para o recibo.

## Fluxo

1. Parte-se do documento da clínica e troca-se cada trecho variável por um marcador, por exemplo `{{ paciente.nome }}` ou `{{ recibo.valor }}`.
2. O arquivo `.docx` fica no segundo cérebro, junto de uma nota que declara os campos e a origem de cada um.
3. O gestor vê uma prévia em PDF e aprova. A aprovação vale para aquele arquivo exato (hash): qualquer alteração exige nova aprovação.
4. Na emissão, o servidor preenche o Word com os dados da Agenda, converte para PDF e guarda o documento emitido, como hoje.

## Pontos técnicos

- Preenchimento: `docxtpl` (variáveis e linhas de tabela repetidas dentro do próprio Word), em ambiente restrito, porque o modelo é um arquivo enviado por pessoa.
- Conversão: LibreOffice sem interface, no servidor. Aumenta a imagem Docker (ver spec 038).
- As fontes usadas pela clínica precisam estar instaladas no servidor, senão o layout muda.
- Campo obrigatório sem valor ou marcador desconhecido impede a emissão.
- Os modelos atuais em Markdown continuam funcionando.

## Relação com os relatórios

Como o Word já traz tabelas que se repetem, este mesmo mecanismo pode atender os relatórios (fechamento mensal), no lugar de ensinar tabelas ao gerador atual. Recomendação: fazer esta spec antes da fatia de relatórios.

## Modelo de contrato recebido

`docs/contrato_base.docx` (conferido em 2026-12-05; fora do git até ir para o segundo cérebro): logo no cabeçalho, uma tabela e marcadores entre parênteses, sem dados de pacientes.

- Marcadores: nome e CPF do paciente; nome, CPF e endereço completo do responsável financeiro; nome e CRP do psicólogo; data da anamnese; valor da sessão; data de geração. O nome do psicólogo aparece com duas grafias, a unificar.
- Fontes: Arial e Segoe UI. A Segoe UI é da Microsoft e não vem no Linux: usar uma substituta ou instalar com licença.

## Regras do contrato a conferir com o sistema

| Cláusula | Sistema hoje |
|---|---|
| Desmarcar com 24h; falta é cobrada | Igual |
| Multa de 10% se o pagamento passar para o mês seguinte | Atendido por configuração: `late_fee_after_days = 0` (padrão 30), com a fatura vencendo no fim do mês |
| Pagamento antes da sessão ou no ato | A conferir |
| 6 sessões em atraso suspendem o tratamento | Não conferido |
| Reajuste de 10% todo março | Não conferido |
| Consulta extra com família ou escola cobrada como sessão | Não conferido |
| Sessão desmarcada pelo psicólogo não é cobrada | Não conferido |
| Não se emite recibo com CPF ou CNPJ | Atendido: o CPF do pagador saiu do recibo. O CNPJ do instituto continua (decisão do dono) |

Decisão do dono (2026-12-05): as cláusulas marcadas como "Não conferido" ou "A conferir" ficam para depois.

## O que a clínica precisa enviar

- O recibo em `.docx`, em branco, sem dados de pacientes (o contrato já foi recebido).
- As fontes, se não forem as comuns do Word.
- A indicação do que muda de um documento para outro.
