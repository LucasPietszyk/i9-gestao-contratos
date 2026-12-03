# Contrato de dados — Gestão de Compras e Gestão de Custos (Fase 1)

Para o acabamento visual (ChatGPT/front). As telas não calculam nada: todos os números vêm de
`custos.painel.custos_ui()` (regras em `dominio.calculos`). O mesmo dicionário alimenta o painel consolidado,
a aba Custos do contrato, a exportação Excel e o JSON.

## 1. Rotas

| Área | URL | Nome | Quem acessa | O que faz |
|---|---|---|---|---|
| Gestão de Compras | `/compras/` | `gestao_compras` | `ver_compras` | Redireciona para Importações |
| | `/compras/importacoes/` | `importar_pedidos` | ver: `ver_compras`; enviar: `gerir_compras` | Upload do arquivo do Omie, situação das bases, histórico (20 por página) |
| | `/compras/importacoes/previa/` | `previa_pedidos` | `gerir_compras` | Empresa compradora (lista fechada ou cadastrar nova) e vínculo projeto → contrato |
| | `/compras/importacoes/<pk>/` | `resultado_importacao` | `ver_compras` | Contagens da importação, projetos sem contrato, divergências (só dos contratos visíveis) |
| | `/compras/budgets/` | `budgets_compras` | `ver_compras` | Carteira de budgets por contrato |
| | `/compras/budgets/<contrato>/importar/` (+ `previa/`) | `importar_budget`, `previa_budget` | `importar_budget` (Diretoria, Gestor, Comercial) | Importa nova revisão do budget |
| | `/compras/itens/` | `itens_compra` | ver: `ver_compras`; classificar: `gerir_compras` | Busca, filtros, paginação (50), classificação linha a linha e em lote |
| | `/compras/projetos/` | `projetos_omie` | ver: `ver_compras`; editar: `gerir_compras` | Projeto do Omie → contrato |
| Gestão de Custos | `/custos/` | `painel_custos` | `ver_compras` | Painel consolidado só de leitura |
| | `/custos/?formato=json` | | `ver_compras` | Mesmos dados do painel em JSON |
| | `/custos/?formato=xlsx` | | `ver_compras` | Exportação Excel (mesmos números) |
| Contrato | `/contratos/<pk>/?aba=custos` | `contrato` | `ver_compras` + acesso ao contrato | Aba Custos, só consulta |

Todas as consultas respeitam `contratos_visiveis()`: Diretoria vê a carteira; os demais só os contratos em que
são membros. Nenhuma rota de compras ou custos devolve receita, custo total ou margem (`ver_margem`).

## 2. Parâmetros do painel (`/custos/`)

| Parâmetro | Valores | Padrão |
|---|---|---|
| `contrato` (vários) | id do contrato | todos os visíveis, exceto encerrados |
| `cliente` (vários) | id do cliente | todos |
| `segmento` (vários) | id do segmento ou `sem` | todos. Segmento efetivo = do contrato, senão do cliente |
| `categoria` (vários) | código da categoria ou `a_classificar` | todas |
| `base` | `vigente`, `original` | `vigente` |
| `medida` | `comprometido` (aprovado + em aprovação), `comprado` (só aprovado) | `comprometido` |
| `perspectiva` | `categoria`, `contrato`, `cliente`, `segmento`, `empresa` | `categoria` |
| `limpar=1` | limpa os filtros guardados na sessão | |
| `formato` | `json`, `xlsx` | HTML |

Os filtros ficam na sessão (`filtros_gestao_custos`) enquanto a pessoa navega; `/custos/` sem parâmetros volta
ao último recorte.

## 3. Objeto de valores (`Consolidado`) — usado em todos os níveis

Mesmo formato para total, categoria, grupo, material e linhas de perspectiva. No JSON, valores em texto com
duas casas (`"1234.50"`) e `null` quando não há referência.

| Campo | Significado |
|---|---|
| `chave`, `rotulo` | identificação e texto para tela |
| `orcado` | budget vigente do recorte |
| `orcado_original` | budget da 1ª revisão (nunca apagado) |
| `variacao_budget` | vigente − original |
| `comprado` | pedidos aprovados (todas as classes) |
| `em_aprovacao` | pedidos não aprovados, não cancelados (todas as classes) |
| `comprometido` | comprado + em aprovação |
| `comprado_previsto`, `em_aprovacao_previsto`, `comprometido_previsto` | só compras **previstas** (contrato tem budget na categoria) |
| `nao_previsto` | compras em categoria sem budget num contrato que tem budget |
| `sem_budget` | compras de contratos sem nenhum budget |
| `saldo_apos_aprovados` | orçado − comprado previsto (`null` sem referência) |
| `saldo_com_pendencias` | orçado − comprometido previsto (`null` sem referência) |
| `pct_comprado`, `pct_comprometido` | % sobre o orçado, 2 casas (`null` sem referência) |
| `desvio` | comprometido previsto − orçado, quando positivo |
| `comparavel` | `false` quando o budget não é detalhado neste nível (grupo sem detalhe, material, empresa) |
| `tem_referencia` | `comparavel` e orçado > 0 |
| `faixa`, `faixa_rotulo` | situação (tabela abaixo) |

### Situação (`faixa`) — sempre exibir o texto, nunca só a cor

| Código | Rótulo | Regra (% comprometido) | Selo CSS |
|---|---|---|---|
| `normal` | Normal | < 80% | `st-normal` |
| `atencao` | Atenção | 80% a < 95% | `st-atencao` |
| `avaliar` | Avaliar o restante | 95% a 100% | `st-avaliar` |
| `desvio` | Acima do budget | > 100% | `st-desvio` |
| `sem_referencia` | Sem budget de referência | sem orçado | `st-sem_referencia` |
| `nao_comparavel` | Budget não detalhado neste nível | `comparavel = false` | `st-nao_comparavel` |

Ausência de budget nunca aparece como 0% nem como economia.

## 4. Estrutura devolvida por `custos_ui` / JSON

```
{
  base, medida, perspectiva, filtros: {contratos[], clientes[], segmentos[], categorias[]},
  contratos: [{id, codigo}],
  total: Consolidado,
  categorias: [ Consolidado + {grupo_comparavel, grupos: [ Consolidado + {materiais: [
      Consolidado + {descricao, codigo, unidade, quantidade,
                     pedidos: [{numero, contrato, fornecedor, valor, aprovado, classe}]} ]} ]} ],
  perspectivas: [Consolidado],          // vazio quando perspectiva = categoria
  barras: [{rotulo, base, medida, nao_previsto, w_base, w_medida, w_nao_previsto, acima}],
  indicadores: {categorias_acima[], nao_previstas[{contrato, valor}], contratos_sem_budget[],
                itens_a_classificar, valor_a_classificar, pedidos_atrasados[], pedidos_sem_situacao,
                divergencias[], pedidos, cancelados},
  ultimas_importacoes: [{empresa, quando, dias}]
}
```

- `classe` do pedido: `previsto`, `nao_previsto`, `sem_budget`.
- `barras`: larguras em % já calculadas no backend (escala comum = maior valor entre budget e compras).
  `w_nao_previsto` desenha a parte não prevista empilhada (hachurada).
- Grupos especiais: `Sem grupo` (item sem grupo reconhecido) e `Diferença entre pedido e itens` (fecha com o
  valor do pedido no Omie; fica a classificar).
- Categoria `null` = A classificar.

## 5. Aba Custos do contrato

Contexto `compras` (de `custos.servicos.resumo`): `ui` (o mesmo `custos_ui` filtrado pelo contrato),
`orcamento` (vigente), `original`, `pedidos` (com `conta`, `aprovado`, `atrasado`, `ausente`, `pendentes`,
`categorias`), `alertas` (`tipo` = `risco` ou `informacao`, `texto`, `pedidos`, `valor`, `link`), `projetos`,
`ultimas`. A aba não tem botões de importação: atalhos para Gestão de Compras e Gestão de Custos.

## 6. Componentes de tela (templates/custos)

| Parcial | Recebe | Uso |
|---|---|---|
| `_cards.html` | `ui` | 6 indicadores do topo |
| `_barras.html` | `ui` | Previsto × comprado por categoria |
| `_arvore.html` | `ui` | Tabela expansível categoria › grupo › material › pedido |
| `_valores.html` | `v` (Consolidado) | Colunas de uma linha da árvore |
| `_situacao.html` | `v` | Selo da faixa |
| `_bases.html` | `ultimas` | Situação da base do Omie por empresa compradora |
| `_abas_compras.html` | `aba_compras` | Abas da Gestão de Compras |

Valores em dinheiro levam `data-money` (modo apresentação). Textos de ajuda só em `core/glossario.py`.
