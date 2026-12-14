# 037 — Módulo `nfse`: emissão de NFS-e pela Central, com o Corvo como emissor (spec)

**Status:** aprovada para registro em 2026-12-05; **não implementada**.

## Contexto

O contrato do piloto (§8.2) prevê, como brinde e depois do piloto em uso, emissão, consulta e
cancelamento de NFS-e em Campo Grande/MS, para um CNPJ, um certificado e um município, sempre com
confirmação humana. O emitente é optante do **Simples Nacional**.

## Decisões

1. **Fluxo:** comando pelo MCP, busca dos dados no Agenda, **romaneio de emissão**, aprovação da
   gerência na Central, emissão, entrega da nota ao cliente.
2. **Emissor:** [corvo-nfse](https://github.com/corvo-technology/corvo-nfse) (AGPL-3.0), como serviço
   separado e **sem alteração de código**, chamado pela API REST. Modificar o Corvo obriga a publicar
   as modificações; copiar código dele para este repositório não é permitido.
3. **O MCP do Corvo não é ligado ao chat:** ele emite e cancela sem passar pela Central.
4. **Onde cada coisa fica**

| Camada | Responsabilidade |
|---|---|
| Agenda | O que pode ser faturado, dados de quem paga e situação da nota de cada pagamento |
| Segundo cérebro | Regras e modelos: código do serviço, alíquota, texto da descrição, mensagem e quem aprova. Nenhum nome, CPF, valor ou certificado |
| Módulo `nfse` (Central) | Romaneio, aprovação com PIN, chamada ao emissor, registro do XML, do PDF e de quem fez |

5. **Romaneio:** documento gerado e congelado pela Central, com hash (PDF e CSV). Dado errado se
   corrige no Agenda e gera outro romaneio. Não é nota do vault.
6. **Sem emissão em duplicidade:** `Idempotency-Key` derivada do pagamento; o Agenda guarda a situação
   da nota e não oferece de novo o que já foi emitido ou está em emissão.
7. **Papéis:** montar o romaneio pode ser pedido por qualquer perfil; aprovar, emitir e cancelar são
   do administrador.
8. **Descrição da nota genérica**, sem informação clínica.

## Teste

Primeiro no ambiente de testes da Sefin (Produção Restrita), com **o certificado A1 do prestador**
(Tiago), cadastrado por ele direto no Corvo. O certificado e a senha nunca vão para o repositório, o
chat, o vault ou os logs. Esse teste valida o fluxo; **não** valida a inscrição municipal nem o
certificado do Instituto, que exigem um segundo teste antes de produção.

## Pré-requisitos antes de implementar

- Piloto financeiro em uso (contrato §8.2).
- Confirmar que Campo Grande emite pelo padrão nacional (o Corvo não verifica a adesão do município).
- Certificado A1 do prestador válido, com CNPJ habilitado a emitir NFS-e no ambiente de testes.
- Do Instituto: certificado A1, inscrição municipal, código do serviço e alíquota (contador).

## A prever já (antes do módulo)

- **CPF e endereço de quem paga** no cadastro do Agenda. As secretárias estão conferindo as fichas:
  pedir que já completem.
- Definir com o contador se a nota nasce na sessão realizada ou no pagamento (proposta: no pagamento,
  junto do recibo).

## Em aberto

- **Envio por WhatsApp:** fora do escopo contratual (§2 e §6.2); combinar por escrito. Se entrar, só
  para telefone conferido, com autorização do responsável; há telefones provisórios e compartilhados.
- Prazo e regra de cancelamento aceitos pelo município.
- Regras do Simples a partir de 2027: conferir a situação do Corvo antes de implementar.
- **Regime tributário do Instituto:** confirmar com o contador que é o Simples Nacional. Fora dele, o
  Corvo não serve (ver o adendo abaixo).

## Adendo de 2026-12-14: o que foi conferido

**Campo Grande** ([SEFAZ](https://www.campogrande.ms.gov.br/sefaz/reforma-tributaria-do-consumo/)):

- Optantes do Simples: desde a competência 11/2026 emitem **só pelo Emissor Nacional** (Resolução
  CGSN nº 191/2026). Isso responde, para o Simples, o pré-requisito "emite pelo padrão nacional".
- Não optantes: emitem pelo emissor próprio do município, que o Corvo não atende. Nesse caso esta
  spec precisa de outro emissor.
- Vale a competência da nota, não a data da emissão. Cancelamento e substituição são feitos no
  ambiente em que a nota foi emitida.
- O código de tributação nacional e o desdobro municipal estão na
  [tabela do município](https://nfse.campogrande.ms.gov.br/notafiscal/paginas/portal/index.html#/tabela).

**IBS/CBS no Simples:** a página do município fala em 01/01/2027. A
[documentação do Corvo](https://github.com/corvo-technology/corvo-nfse/blob/main/docs/fiscal/limitations.md)
cita o Ato Conjunto RFB/CGIBS nº 7/2026, com parte dos casos em 01/01/2027 e os demais em 01/03/2027,
e registra as regras do Simples de 2027 como pendentes. Conferir as duas coisas antes de produção.

**Corvo:** repositório criado em 2026-10-12, quase todo o código de uma pessoa, 32 issues abertas.
Precisa de PostgreSQL, Redis e armazenamento S3. Por isso o módulo `nfse` deve falar com o emissor por
uma interface pequena, que permita trocá-lo. Antes de usar o SDK Python do Corvo, conferir a licença
dele; sem isso, chamar a API REST direto.

**Ordem proposta:** esqueleto do módulo com emissor simulado (sem certificado), depois teste de fluxo
na Produção Restrita com o certificado do prestador. A emissão real continua depois do piloto em uso.
