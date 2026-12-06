# Regras do projeto brm-ai-framework

## Central de Ações: celular em primeiro lugar

A Central de Ações (`dashboard/src/pages/Acao.tsx`, link `/acao/<id>`) tem de ser **100% utilizável no celular**. A secretária e o gestor confirmam ações, anexam comprovantes e informam o PIN pelo telefone.

Toda mudança que toque a Central (ou qualquer tela que ela abra) deve manter:

- Layout em coluna única a partir de 360 px de largura, sem rolagem horizontal da página.
- Campos de texto com fonte de pelo menos 16 px (o iPhone dá zoom em fontes menores) e área de toque de pelo menos 44 px nos botões e campos.
- Botões de ação em largura total no celular, com "Confirmar" separado de "Cancelar ação".
- Tabelas viram blocos empilhados no celular (classe `data-table-empilhada`, com `data-label` nas células).
- Anexo de comprovante pelo seletor do aparelho (câmera, galeria ou arquivos), sem depender de arrastar e soltar.
- PIN com teclado numérico (`inputMode="numeric"`).
- Funciona com os temas claro e escuro.

Antes de dar uma mudança na Central como pronta, conferir a tela em 390 px de largura (por exemplo, um iframe de 390 px em uma aba do navegador). Está na spec 041.
