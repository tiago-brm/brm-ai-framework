# 041: Visual do produto e logo do cliente

Status: planejada (2026-12-05), começa depois do agendamento pelo chat e dos e-mails da spec 039. Substitui, para o framework, o design system adotado na spec 036.

## Decisões do dono

- Aplicar o design system da BRM em **todo** o visual do produto, com todos os temas.
- O logo do cliente é **parametrizável e enviado por upload**. O produto atende vários clientes: nada de um cliente específico no código.

## Fonte do visual

`brm-rpa-studio/docs/design-system/` (guia, `tokens.css`, `tokens.json`, `examples/preview.html`, `assets/`).

- Tokens copiados para o framework, com a origem e a data anotadas. O framework não depende da pasta do outro projeto em tempo de execução.
- Temas claro e escuro, seguindo o sistema e com escolha da pessoa.
- Fontes Plus Jakarta Sans, Inter e JetBrains Mono, servidas pelo próprio painel, sem CDN externo.
- Logos da BRM sem nenhuma alteração. Ainda não existe a versão em SVG: usar os PNG.

## Abrangência

Todas as telas do painel e da Central: acesso, PIN, ações, anexo de comprovante, lista de lançamentos, administração, estados vazios, de erro e de carregamento. Responsivo e acessível. **A Central de Ações precisa ser completamente utilizável no celular** (regra permanente, em `CLAUDE.md`): coluna única, campos de 16 px ou mais, toques de 44 px ou mais, botões em largura total, tabelas empilhadas, anexo pelo seletor do aparelho.

## Logo do cliente

- Envio e troca pelo gestor, em uma tela de configuração; remoção volta ao logo da BRM.
- Duas versões: para tema claro e, opcionalmente, para tema escuro. Sem a segunda, usa a primeira.
- PNG, JPG ou WebP, até 1 MB, tipo conferido pelo conteúdo. SVG fica de fora, porque pode carregar código.
- Guardado na pasta de dados do cliente, nunca no git. Entra no backup.
- Nome de exibição do cliente também configurável.
- A leitura do logo é pública (aparece na tela de acesso); envio, troca e remoção exigem gestor e ficam na auditoria.
- Logo do cliente em destaque; marca BRM discreta no rodapé.

## Fora desta entrega

Cores próprias por cliente e logo do cliente nos documentos PDF (os modelos Word da spec 040 já trazem o timbrado).
