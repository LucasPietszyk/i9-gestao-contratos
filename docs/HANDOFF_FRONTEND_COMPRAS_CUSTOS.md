# Acabamento visual — Gestão de Compras e Gestão de Custos (Fase 1)

Para o ChatGPT/Codex trabalhar no frontend. O backend da Fase 1 está pronto e testado. Esta etapa é só visual:
layout, hierarquia, responsividade e acessibilidade. Nenhuma regra de negócio muda.

## Base

- Repositório: `LucasPietszyk/i9-gestao-contratos`, branch `v1.2-testes-usuario` (commit da Fase 1: `d14998a`).
- Não publicar na `main` nem no GitHub corporativo.
- Leia antes: `CLAUDE.md`, `docs/CONTRATO_DADOS_COMPRAS_CUSTOS.md` (rotas, campos, estados, filtros, componentes).
- Telas atuais (capturas com os dados de demonstração): `docs/telas/10_*` a `16_*`.

## Como ver as telas

No Mac: dois cliques em `iniciar_demo.command` → http://127.0.0.1:8003, usuário `diretoria` (ou `suprimentos`,
`comercial`, `financeiro`), senha `demo1234`. O atalho migra com cópia de segurança e inclui budget e pedidos
fictícios de compras na base de demonstração.

Em outro ambiente:
```
DJANGO_DEBUG=1 python manage.py migrate
DJANGO_DEBUG=1 python manage.py seed_demo
DJANGO_DEBUG=1 python manage.py runserver
```

| Tela | URL | Template |
|---|---|---|
| Gestão de Custos (painel) | `/custos/` | `templates/custos/painel.html` |
| Aba Custos do contrato | `/contratos/<id>/?aba=custos` | `templates/custos/aba.html` |
| Importações do Omie | `/compras/importacoes/` | `templates/custos/importacoes.html` |
| Prévia da importação | depois de enviar um arquivo | `templates/custos/previa_pedidos.html` |
| Resultado da importação | `/compras/importacoes/<id>/` | `templates/custos/resultado_importacao.html` |
| Budgets comerciais | `/compras/budgets/` | `templates/custos/budgets.html` |
| Importar / prévia do budget | `/compras/budgets/<contrato>/importar/` | `importar_budget.html`, `previa_budget.html` |
| Itens e classificação | `/compras/itens/` | `templates/custos/itens.html` |
| Projetos do Omie | `/compras/projetos/` | `templates/custos/projetos.html` |

Parciais compartilhadas (painel e aba usam as mesmas): `_cards`, `_barras`, `_arvore`, `_valores`, `_situacao`,
`_bases`, `_abas_compras`, `_origem`.

## Pode mudar

- `templates/custos/*.html`, o bloco de menu de `templates/base.html` (só os itens Gestão de Compras / Gestão de Custos).
- `static/css/app.css` (regras de `.barras-pc`, `.arvore-custos`, `.cards-compras`, `.filtros-painel`, selos `st-*`)
  e `static/js/campos-ui.js` para comportamento de interface.

## Não mudar

- `custos/painel.py`, `custos/servicos.py`, `custos/views.py`, `dominio/*`, modelos e migrações.
- Nenhum cálculo no template ou no JavaScript: os números, percentuais, faixas e as larguras das barras
  (`w_base`, `w_medida`, `w_nao_previsto`) já vêm prontos do backend.
- Permissões continuam no servidor. Esconder botão não substitui permissão.

## Regras de tela (CLAUDE.md)

- Valor em dinheiro leva `data-money` (modo "Ocultar valores").
- Situação sempre com texto, nunca só cor: selos `st-normal`, `st-atencao`, `st-avaliar`, `st-desvio`,
  `st-sem_referencia`, `st-nao_comparavel`.
- Sem budget aparece como "–" ou "Sem budget de referência", nunca 0% nem economia.
- Textos de ajuda só em `core/glossario.py`, com `{% ajuda "chave" %}`.
- Formatos: `brl`, `brl0`, `pct2`, `num` (`core/templatetags/formatos.py`); nome de usuário com `|pessoa`.
- Português do Brasil. Azul-marinho I9TMG `#173E56`.

## Pontos de acabamento já identificados

1. Celular: as barras do painel ficam estreitas e a tabela analítica exige rolagem lateral (ver
   `10_gestao_custos_celular.png`). Sugestão: barras empilhadas com os valores embaixo; árvore em cartões por nível.
2. Filtros de seleção múltipla (`select multiple`) pouco amigáveis: trocar por caixas com busca e marcação,
   mantendo os mesmos nomes de parâmetro (`contrato`, `cliente`, `segmento`, `categoria`, vários valores).
3. Budgets comerciais: a tabela passa da largura em telas de 1440 px.
4. Itens e classificação: linha alta por causa do select de categoria; destacar o que está "a classificar".
5. Tabela analítica: diferenciar visualmente os níveis (categoria, grupo, material) e o "budget não detalhado".
6. Conferir no Safari (Mac e iPhone).

## Antes de entregar

```
DJANGO_DEBUG=1 python manage.py test
```
Os testes procuram estes textos nas telas. Se mudar algum, ajuste o teste junto e explique:
"Compras × budget", "O que foi comprado", "Aço (matéria-prima)", "Ver na Gestão de Custos",
"Previsto × comprometido por categoria", "Componentes (itens comerciais)", "Revisado (rev. 2)",
"não acessa os custos", "Resultado da importação", "(sem acesso)" e o aviso
"<b>EMPRESA</b> atualizada <b>hoje" do `_bases.html`.
