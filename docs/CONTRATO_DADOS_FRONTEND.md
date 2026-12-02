# Contrato de dados backend → frontend: painel de faturamento

Fonte única: `faturamento/painel.py` (`finance_ui`). O frontend **só exibe**: nenhum cálculo financeiro em
template ou JavaScript. Regras em `docs/DECISIONS.md` (D23, D29–D34).

## Onde chega

| Canal | Como | Observação |
| --- | --- | --- |
| Template | `templates/faturamento/previsao.html`, variável `finance_ui` (dicionário) | mesma tela `/faturamento/` |
| JSON | `GET /faturamento/?visao=faturamento&inicio=AAAA-MM&meses=N&formato=json` | Decimal vem como texto (`"1234.56"`); datas ISO |

Permissão: `ver_previsao` (diretoria, gestor, comercial, financeiro); só contratos que o usuário enxerga.
Custo e margem **não** entram aqui (ficam em `ver_margem`).

## Convenções

- Valores em R$ como `Decimal` com 2 casas. Base única: **valor da NF própria** (a NF do BM sai líquida de
  amortização e retenção; a NF de adiantamento conta como faturado).
- Percentuais de **0 a 100** (ex.: `55.02` = 55,02%). `None` quando não há base (divisão por zero).
- Indicadores do topo são **acumulados** (independentes do período). `performance` é **do período**
  (`inicio` + `meses`).

## Indicadores acumulados (carteira; os mesmos campos existem por contrato em `contratos[]`)

| Campo | Fórmula | Significado |
| --- | --- | --- |
| `valor_original` | total da 1ª revisão aprovada da EAP | valor assinado |
| `aditivos` | `vigente − valor_original` | aditivos aprovados (até existir o módulo de aditivos) |
| `vigente` | total da revisão vigente da EAP | valor contratual bruto, inclui faturamento direto |
| `faturamento_direto` | FD realizado nos BMs + `fd_saldo_a_realizar` do contrato; se vazio, itens diretos da EAP | parte do escopo faturada direto por terceiros |
| `fd_origem` | `informado` ou `eap` | de onde veio o FD (por contrato) |
| `vigente_proprio` | `vigente − faturamento_direto` | o que a empresa fatura |
| `faturado` | Σ NFs válidas (inclui adiantamento) | faturado acumulado |
| `pct_faturado` | `faturado ÷ vigente_proprio` | rosca 1 |
| `saldo_a_faturar` | `vigente_proprio − faturado` | rosca 1 |
| `medido` | Σ valor aceito dos BMs aprovados | rosca 2 |
| `pct_medido` | `medido ÷ vigente` | rosca 2 |
| `residual_a_medir` | `vigente − medido` | rosca 2 (não confundir com saldo a faturar) |
| `bm_aprovado_nao_faturado` | Σ (líquido do BM − NFs alocadas) dos BMs aprovados/liberados | firme |
| `bm_em_aprovacao` | Σ líquido proposto dos BMs em revisão ou com o cliente | rascunho não entra |
| `projecao_futura` | Σ projeções não cobertas por BM, do mês atual em diante | |
| `projecao_vencida` | Σ projeções de meses passados não cobertas | precisa de NF ou reprogramação |
| `programado` | `bm_aprovado_nao_faturado + bm_em_aprovacao + projecao_futura` | rosca 3 |
| `sem_programacao` | `saldo_a_faturar − programado` (negativo = projeção acima do saldo) | rosca 3 |
| `pct_cobertura` | `programado ÷ saldo_a_faturar` (pode passar de 100) | rosca 3 |
| `status_cobertura` | `integral` · `parcial` · `sem_programacao` · `acima_do_saldo` · `sem_saldo` (tolerância R$ 1) | alerta |
| `adiantamento_a_amortizar` | Σ adiantamentos − Σ amortizado | |
| `retencoes_a_liberar` | Σ retido nos BMs aprovados | volta a ser faturado na liberação |
| `recebido` | Σ recebimentos válidos | baixas registradas (D35) |
| `saldo_a_receber` | Σ (NF − descontos − recebido) das NFs emitidas | |
| `a_receber_vencido` | parte do saldo a receber com vencimento previsto antes de hoje | alerta |
| `a_receber_estimado` | `saldo_a_receber − a_receber_vencido` | a vencer |
| `proximo_faturamento_mes` / `_valor` | 1º mês ≥ atual com valor programado | |
| `encerramento_previsto` | término do contrato; vazio = último mês programado | |
| `mes_referencia` | 1º dia do mês atual | divide passado/atual/futuro |

Identidade testada: `saldo_a_faturar = residual a medir próprio − adiantamento_a_amortizar + retencoes_a_liberar`
(+ adiantamento ainda não faturado).

## Listas

| Campo | Itens | Uso |
| --- | --- | --- |
| `contratos[]` | todos os indicadores acima + `contrato_id`, `codigo`, `cliente`, `descricao`, `responsavel`, `status` | visão executiva por contrato |
| `por_cliente[]` | `cliente`, `vigente`, `faturado`, `saldo_a_faturar`, `participacao` (% do vigente da carteira) | gráfico 5 |

## Realizado × Projetado (`performance[]`, um item por mês do período)

| Campo | Fórmula | Observação |
| --- | --- | --- |
| `mes`, `label` | data e rótulo (`Nov/26`) | |
| `estado` | `encerrado` (mês passado) · `em_andamento` (mês atual) · `futuro` | futuro nunca é desempenho negativo |
| `baseline` | valor do mês na versão marcada como baseline | nunca muda |
| `forecast` | previsão viva do mês (NF + saldo de BM + projeções, com reprogramações) | |
| `projetado`, `projetado_versao` | valor do mês na versão vigente no início do mês (sem versão anterior: baseline) | base do atingimento |
| `realizado` | faturamento: Σ NFs válidas da competência; recebimento: Σ recebimentos do mês. `None` no futuro | |
| `desvio`, `desvio_pct` | `realizado − projetado`; ÷ projetado — só mês encerrado | |
| `atingimento` | `realizado ÷ projetado` — só mês encerrado | |
| `atingimento_parcial` | idem, só no mês em andamento | sem cor de desvio |
| `desvio_baseline` | `realizado − baseline` — só mês encerrado | |
| `baseline_acum`, `forecast_acum`, `realizado_acum` | somas acumuladas no período (`realizado_acum` até o mês atual) | curva acumulada |

Também: `performance_baseline` (nome da baseline; `None` = ainda não há versão congelada → lista vazia),
`desvios_contratos[]` e `desvios_clientes[]` (`baseline`, `projetado`, `realizado`, `desvio`, `desvio_pct`,
`atingimento` nos meses encerrados do período, ordenados pelo maior desvio absoluto).

Na visão `recebimento`, as séries usam o mês previsto de recebimento e o valor líquido de descontos. A origem `recebido` (só nesta visão) traz os recebimentos efetivos; a linha `faturado` passa a carregar só o saldo ainda não recebido.

## Versões congeladas

`Admin › Versões da previsão › Adicionar`: congela a previsão atual (nome, motivo, baseline sim/não). Só uma
baseline da carteira; versões nunca mudam. Revisões novas (R03, R04…) passam a ser o "projetado" dos meses
que começarem depois delas.

Baseline por contrato (D42): aba Planejamento › Congelar baseline (Diretoria). B0, B1… valem a partir do mês
seguinte. Em `performance[]`, `baseline` de cada mês soma a baseline de cada contrato em vigor no início do mês
(sem baseline própria: a da carteira); `projetado` usa a versão mais recente congelada antes do mês, da carteira
ou do contrato. `performance_baseline` traz o nome (ex.: "R02 – baseline de implantação" ou "B1").

## Aba Planejamento do contrato (`painel.planejamento_do_contrato`)

`financeiro` (mesmos campos de `contratos[]`), `meses[]`, `totais`, `tem_baseline`, `baselines[]`, `historico[]`,
`fixo_programado`, `mes_atual`. Cada item de `meses[]`:

| campo | significado |
| --- | --- |
| `chave`, `rotulo`, `editavel` | "2026-12", "Dez/26"; editável do mês atual em diante |
| `baseline` | baseline do contrato em vigor no mês (None sem baseline) |
| `projecao` | soma das projeções do mês (único valor editável) |
| `bm_aprovado` | BM aprovado no mês de faturamento: parte com NF no mês da NF + saldo sem NF no mês previsto |
| `bm_em_aprovacao`, `faturado` | da previsão; faturado = NFs emitidas do mês |
| `desvio` | só mês encerrado: faturado − baseline (sem baseline: − projeção); None no atual e futuros |
| `a_reprogramar` | projeção de mês encerrado não coberta por BM |
| `cobertura_bm` | quanto o BM do mês abate a projeção (para a prévia de cobertura no navegador) |
| `situacao`, `situacao_texto` | faturado, parcial, bm_aprovado, bm_em_aprovacao, nao_realizado, projetado, vazio |

A grade (`static/js/planejamento.js`) só mostra prévia de soma e cobertura; grava tudo de uma vez em
`POST /faturamento/planejamento/<contrato>/salvar/` (`dados` = JSON `{valores: {"AAAA-MM": "valor"}, movimentos:
[{de, para, valor}], motivo}`) e divide valores por `GET …/distribuir/?valor=&mes=AAAA-MM`.
