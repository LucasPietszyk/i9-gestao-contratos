# Auditoria — Gestão de Compras, Custos e Governança (base: `v1.2-testes-usuario` @ `59b03e9`)

Referência: especificação "Evolução da Gestão de Compras, Custos e Governança Orçamentária" (03/12/2026).
Não há commits no GitHub depois de `59b03e9`.

## 1. O que já está implementado

| Área | Onde | Situação |
|---|---|---|
| Budget de compras por contrato | `custos.OrcamentoCompras` + `LinhaOrcamento`; `importacao.ler_budget/gravar_budget` | Importa a planilha do orçamentista por título de seção; baseline = soma das linhas; diferença para o resumo exige justificativa; nova importação = nova revisão (a rev. 1 fica guardada) |
| Pedidos do Omie | `PedidoCompra` + `ItemPedido`; `ler_pedidos/gravar_pedidos` | Listagem por pedido e relatório por item (inclusive tabela dinâmica); chave empresa + número; reimportação sem duplicar; transação única |
| Vínculo projeto → contrato | `ProjetoOmie` | Vários projetos por contrato; "não importar" lembrado; sugestão pelo código |
| Classificação | `dominio/classificacao.py`; `reclassificar`, `classificar` | Regras fixas (grupo + categoria); correção manual prevalece e ensina produto e fornecedor |
| Indicadores por contrato | `dominio.calculos.resumo_compras`; `custos.servicos.resumo` | Budget × comprado aprovado × em aprovação × saldo por categoria; alertas |
| Histórico de importações | `ImportacaoOmie` | Registro só de inserção (quando, quem, arquivo, contagens, números) — sem tela própria |
| Telas | Aba Custos do contrato; "Compras × budget" (lista de itens, importação Omie); importação do budget na aba | Funcionais |
| Permissões | `ver_compras`, `gerir_compras` (Diretoria, Gestor, Suprimentos) | Margem continua em `ver_margem` |
| Auditoria | `Auditado` (inclui update/bulk) e sinais de exclusão | Vale para todos os models de negócio do app `custos` |

## 2. O que se reaproveita

- Models do app `custos` (base centralizada única; nada é duplicado por contrato).
- Leitura dos arquivos, vínculo de projetos, classificação e aprendizado.
- Funções puras de `dominio` (situação do pedido, partes do pedido, resumo por categoria).
- Padrão do painel de faturamento: um serviço único que monta um dicionário para a tela e para JSON
  (`faturamento/painel.py` → `finance_ui`), documentado em `docs/CONTRATO_DADOS_FRONTEND.md`.
- Filtros de formato (`brl`, `pct`), `data-money` (modo privacidade), `{% ajuda %}` e `core/glossario.py`.

## 3. O que precisa ser refatorado (Fase 1)

| Ponto | Hoje | Passa a ser |
|---|---|---|
| Separação de áreas | Importação e consulta misturadas (aba Custos tem botões de importação) | **Gestão de Compras** (operação) · **Gestão de Custos** (consulta) · aba Custos do contrato (consulta, com atalhos) |
| Cálculo dos indicadores | `servicos.resumo` só por contrato | `custos/painel.py`: fonte única para contrato, carteira, filtros e perspectivas; a aba do contrato usa o mesmo serviço |
| Indicadores | Sem budget original × vigente; um só "saldo" | Os 14 indicadores do item 9 em `dominio.calculos`, com estado "sem referência" |
| Comparação por grupo | Budget só por categoria | `LinhaOrcamento.grupo` preenchido pelas mesmas regras; comparação por grupo só onde o budget tem grupo |
| Resultado da importação | Mensagem curta | Tela de resultado com projetos novos, sem vínculo, itens classificados, pendentes e divergências |
| Empresa compradora | Texto livre em maiúsculas | Nome padronizado (sem pontuação nem sufixo societário), escolhido de uma lista na prévia |
| Lista de itens | Limite de 500, sem busca | Paginação, busca por descrição/código/fornecedor/pedido, descrição completa, classificação em lote |
| Ícone de ajuda | Só `title` (não abre por clique, toque nem no Safari) | Botão acessível que abre a explicação por mouse, clique, teclado e toque |
| Aprendizado por fornecedor | Vale sempre que nenhuma regra reconhece o item | Só quando todas as correções manuais daquele fornecedor caíram na mesma categoria |

## 4. Alterações em models (Fase 1)

| Model | Mudança | Migração |
|---|---|---|
| `contratos.Segmento` (novo) | Lista editável de segmentos (D48) | nova tabela |
| `contratos.Cliente` | `segmento` (opcional) | campo novo, sem perda |
| `custos.LinhaOrcamento` | `grupo` | campo novo + preenchimento pelas regras |
| `custos.ItemPedido` | `item_omie` (sequência do item no pedido) | campo novo — base para identificador estável |
| `custos.ImportacaoOmie` | contagens do resultado e detalhes (projetos sem vínculo, divergências) | campos novos |
| `custos.PedidoCompra` / `ImportacaoOmie` | empresa no nome padronizado | migração de dados (sem colisão; se houver, mantém o nome antigo e avisa) |

Todas as migrações são aditivas. O atalho `iniciar_teste.command` / `migrar_com_backup` copia o banco antes.

## 5. Serviços

| Serviço | Responsabilidade |
|---|---|
| `dominio.calculos` | Indicadores do item 9, faixas de consumo (parametrizáveis), estado "sem referência" |
| `custos/painel.py` (novo) | `custos_ui(contratos, filtros, ...)`: cards, Previsto × Comprado, árvore Categoria → Grupo → Material → Pedido, perspectivas (categoria, contrato, cliente, segmento, empresa compradora), alertas, carteira de budgets |
| `custos/importacao.py` | Resultado completo da importação, empresa padronizada, `item_omie`, grupo nas linhas do budget, regra do fornecedor |
| `custos/servicos.py` | Passa a delegar ao `painel` (sem cálculo próprio) |

## 6. Permissões

| Ação | Hoje | Proposta Fase 1 | Validar com a Diretoria |
|---|---|---|---|
| Ver compras e custos (sem margem) | Diretoria, Gestor, Suprimentos | + Comercial (consulta a aderência), + Controladoria (perfil novo) | Sim |
| Importar e classificar pedidos do Omie | Diretoria, Gestor, Suprimentos | igual | — |
| Importar budget comercial | Diretoria, Gestor, Suprimentos | Diretoria, Gestor, Comercial (Suprimentos acompanha, não importa) | Sim |
| Aprovar budget e revisões | — | Fase 2 (alçadas) | Sim |
| Margem e receita | `ver_margem` | igual — nada novo aparece para quem não tem | — |

Filtros, JSON e exportações usam só os contratos que o usuário enxerga (`contratos_visiveis`).

## 7. Riscos de integridade

| Risco | Tratamento |
|---|---|
| Duplicar pedidos por variação do nome da empresa | Nome padronizado + escolha em lista |
| Base parcialmente atualizada | Importação inteira em uma transação (já existe) |
| Pedido ausente no último arquivo tratado como cancelado | Não é: só gera alerta de qualidade da informação |
| Revisão de budget alterar o vigente antes de aprovada | Fase 1 mantém o comportamento atual (revisão com motivo vira vigente); a Fase 2 coloca a revisão em aprovação. O original (rev. 1) nunca é apagado |
| Indicador por grupo enganoso | Só compara por grupo quando o budget tem grupo; senão mostra "budget não detalhado por grupo" |
| Classificação errada por fornecedor multiproduto | Regra de unanimidade (item 3) e filtro "revisar" |
| "Saldo" lido como economia | Rótulo "saldo disponível", nunca "economia"; economia só na Fase 3 com critérios |
| Desempenho com muitos itens | Agregação no serviço; paginação nas listas; revisar com SQL agregado se passar de ~50 mil itens |

## 8. Plano por fases

| Fase | Entregas | Depende de |
|---|---|---|
| **1 · Estrutura e indicadores** | Gestão de Compras (Importações + histórico, Budgets comerciais, Itens, Projetos); Gestão de Custos (painel só leitura, Previsto × Comprado, tabela expansível, perspectivas, filtros contrato/cliente/segmento/categoria, exportação); aba Custos em consulta; segmento do cliente; ícone de ajuda | — |
| 2 · Governança orçamentária | Original congelado, revisões com estados e aprovação, segregação, desvios com causa/responsável/prazo, central de pendências | Alçadas da Diretoria |
| 3 · Performance de Suprimentos | Correspondência item orçado × comprado (alocação), preço × quantidade, avanço físico, fornecedores/compradores, forecast | Critério de economia |
| 4 · Custos integrais | NF de entrada, mão de obra, equipamentos, despesas, ETC/EAC, margem | Fase 2 |
| 5 · Controladoria avançada | Fechamento mensal congelado, evolução, curva S, API Omie | Fase 4 |

## 9. Decisões para a Diretoria (respondidas por Lucas em 03/12/2026)

| # | Pergunta | Resposta | Onde ficou |
|---|---|---|---|
| 1 | Alçadas de aprovação do budget e das revisões | Diretoria | Fase 2 (D71) |
| 2 | Quem importa o budget | Comercial; Suprimentos só acompanha | `importar_budget` (D62) |
| 3 | Perfil Controladoria | Usar o Financeiro | sem perfil novo (D63) |
| 4 | Quem vê compras × budget | Comercial e Financeiro também, sem margem | `ver_compras` (D63) |
| 5 | Faixas de consumo | 80% atenção, 95% avaliar, 100% desvio | `FAIXAS_CONSUMO` (D64) |
| 6 | Valor do pedido na comparação | Com IPI e frete | D65 |
| 7 | Critério de economia (Fase 3) | Pediu sugestão | proposta em D71 |
| 8 | Segmento | Cliente e contrato | `segmento_efetivo` (D66) |
| 9 | Empresas compradoras | Por ora só I9TMG; pode ter as de faturamento direto | lista fechada `EmpresaCompradora` (D67) |
| 10 | Fechamento mensal (Fase 5) | Não definido | proposta em D71 |

## 10. Contrato de dados

`docs/CONTRATO_DADOS_COMPRAS_CUSTOS.md` (entregue na Fase 1): campos de `custos_ui`, estados de ausência de
informação, filtros, permissões e o JSON (`?formato=json`).
