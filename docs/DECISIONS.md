# Decisões e hipóteses registradas

Hipóteses adotadas para não bloquear o protótipo (PRD, seção de premissas). Cada uma deve ser confirmada antes da produção.

| # | Decisão / hipótese | Por quê | Confirmar com |
|---|---|---|---|
| D1 | Django 5.2 + templates + HTMX; PostgreSQL em produção, SQLite só em desenvolvimento | Um só código para regra e tela; admin pronto para cadastros; deploy simples | Lucas |
| D2 | Regras de cálculo em módulo puro (`dominio/`) com testes próprios | Cálculo testável sem banco e reaproveitável no faturamento | — |
| D3 | Permissões por perfil + vínculo ao contrato; Diretoria vê toda a organização | PRD: isolamento por contrato e margem restrita | Lucas |
| D4 | Registrar a resposta do cliente (aprovar/devolver) é ação do Gestor do contrato | Quem fala com o cliente | Lucas |
| D5 | Liberar e estornar BM: Diretoria e Gestor | Ato com efeito financeiro | Lucas / Financeiro |
| D6 | Itens em % medem o percentual **incremental** do período; itens por quantidade medem a quantidade do período | Igual à planilha de avanço atual | Lucas |
| D7 | Glosa por item: o aceito não passa do proposto; medida aceita proporcional ao valor aceito | Mantém saldo físico coerente | Lucas |
| D8 | Retenção e amortização calculadas sobre a medição aceita; amortização limitada ao saldo do adiantamento; retenção com base configurável (medição total ou só itens próprios) | Josapar: amortização 25%, retenção 5%; Timac: retenção sobre produto | Financeiro |
| D9 | Faturamento direto: itens marcados "direto" na EAP (herdado do pacote) e NF de terceiros lançada como desconto direto no BM | Separar o que é faturado em nome da I9TMG | Lucas |
| D10 | Valores do BM congelam na aprovação | Vale o que foi emitido, não recálculo posterior | — |
| D11 | Estorno só do último BM; devolução e estorno abrem nova revisão (BM n rev. 1) | Preserva histórico e sequência | Lucas |
| D12 | Importação da EAP: código com pontos define hierarquia; valor do pacote = soma dos filhos; diferença para o total comercial exige justificativa; reimportação bloqueada se houver BM | PRD: conciliação obrigatória | Comercial |
| D13 | Exportação do BM no **modelo padrão I9TMG** (XLSX com fórmulas + página de impressão/PDF). Modelo do cliente (Josapar) fica para quando o arquivo for enviado | Modelo Josapar ainda não recebido | Lucas |
| D14 | Digitação no padrão brasileiro: `1.500` = 1500; `12,5` = 12,5 | Evita lançar 55 kg no lugar de 55.000 kg | — |
| D16 | Blocos de faturamento por contrato: cada empresa que emite NF (cadastro aberto de empresas) tem seu bloco com adiantamento, amortização e retenção; faturamento direto é um bloco sem recebimento | Modelo de BM da I9TMG (I9TMG Projetos + PRAF + direto) e contratos futuros com outras empresas | Lucas |
| D17 | Bloco direto sem adiantamento próprio amortiza do adiantamento do bloco principal, e seus descontos entram na NF da empresa principal | Reproduz a regra Josapar (amortização e retenção sobre a medição total) | Financeiro |
| D18 | Exportação no layout eventograma (medições lado a lado, acumulado, saldo, fechamento por bloco, valor a receber por empresa) | Igual ao modelo m_019 da I9TMG, sem os erros de fórmula encontrados nele | Lucas |
| D19 | Lançamento padrão pelo acumulado ("onde o item está"); o app calcula o período. Planilha de campo protegida para preencher offline | Campo informa avanço físico acumulado ("60% fabricado") | Lucas |
| D20 | Previsão separa a origem de cada valor: faturado (NF emitida), BM aprovado (NF a emitir), BM em aprovação e projeção; projeção de mês com BM é substituída; NF ligada a um BM tira o BM da previsão | Não contar duas vezes; mostrar o que é firme | Lucas |
| D21 | Base real carregada por pacote JSON (fora do repositório) com BMs históricos já liberados e valores congelados como emitidos; Josapar BM1–BM10 consolidados em um BM histórico + BM11 | Itens por BM antigos não existem; o BM11 traz acumulado anterior e avanço do mês | Lucas |
| D22 | NF sem data: dia 25 do mês de competência (premissa DIA_NF_PADRAO); recebimento = NF − descontos lançados (adiantamento, retenção, impostos), pela condição de pagamento | Premissa do app de previsão | Financeiro |
| D15 | ~~Criação de itens do BM em lote não gera uma linha de auditoria por item~~ Substituída pela D26: `bulk_create` agora registra cada item, no lote da operação | — | — |
| D23 | Previsão: o BM do mês abate a projeção pelo valor; a parte coberta fica "substituída" (não soma) e a sobra vira "projeção a reprogramar" (soma, sinalizada). BM em rascunho não abate e não soma | Auditoria externa (item 4): rascunho vazio zerava o mês; substituição integral sumia com a diferença | Lucas |
| D24 | NF só pode ser ligada a BM liberado; o BM fica travado durante o lançamento | Auditoria externa (item 8) | Lucas |
| D25 | Um BM em andamento por contrato garantido por restrição no banco; criação de BM e configuração de faturamento travam a linha do contrato | Auditoria externa (item 11): dois cliques simultâneos geravam erro 500 | — |
| D26 | Auditoria cobre alterações em lote (`update`, `bulk_*`), exclusões (inclusive em massa e em cascata), usuários, perfis, acesso a contratos e login; cada operação tem `lote` e `origem`. Admin não altera NF emitida, revisão aprovada nem item já medido | Auditoria externa (item 7) | — |
| D27 | Seguro por padrão: DEBUG só com `DJANGO_DEBUG=1`; sem ele, exige chave forte e hosts; DEBUG recusado em hospedagem; HTTPS, HSTS e `check --deploy` no build | Auditoria externa (item 9) | — |
| D29 | Sem integração com o Omie: a NF é digitada no app, de preferência ao liberar o BM (uma NF por empresa, opcional); recebimento fica só como previsão, sem baixa | Lucas não usará integração para as notas | Lucas |
| D30 | NF com alocação por BM × bloco (muitos-para-muitos); faturamento parcial mantém o saldo do BM na previsão; cancelar NF devolve o saldo; estornar BM exige cancelar a NF antes | Auditoria externa (itens 1, 2, 3 e 8) | Lucas |
| D31 | Toda migração local passa por `migrar_com_backup`: copia o banco para `backups/` antes de aplicar; nada é apagado | Lucas: "sempre mantenha cópia de segurança para as migrações" | Lucas |
| D32 | Painel de faturamento em base única (valor da NF própria). FD previsto = FD realizado + `fd_saldo_a_realizar` informado no contrato (vazio: itens diretos da EAP). Josapar: saldo de FD 2.245.755,40 (BM11) | A EAP marcava 6,5 mi como FD; o real é 3,1 mi e a R02 bate ao centavo com ele | Lucas (pendente de confirmação) |
| D33 | Versões da previsão congeladas e imutáveis; uma baseline por organização; primeira baseline: "R02 – baseline de implantação" | Preservar o planejado; mesmo nome da planilha | Lucas (pendente de confirmação) |
| D34 | Realizado × Projetado: projetado do mês = versão vigente no início do mês; desvio e atingimento só em mês encerrado; futuro sem desvio; recebimento realizado ausente enquanto não houver baixa | Pedido do Lucas (módulo Realizado × Projetado) | Lucas |
| D35 | Recebimento efetivo por NF: baixa parcial permitida, limitada ao saldo (NF − descontos − recebido); correção só por estorno com motivo; NF com recebimento não se cancela. Permissão: diretoria e financeiro | Testes de uso, itens 5 e 7 (substitui "só previsão" da D29) | Lucas |
| D36 | Data prevista da NF por BM (opcional): move o BM na previsão de faturamento e recebimento; ajustável por quem lança faturamento | Testes de uso, item 5.2 | Lucas |
| D37 | Tela de pendências de faturamento: aprovado aguardando liberação, liberado aguardando NF, parcial, faturado e NFs a receber; NF registrada na página do BM com os valores do BM | Testes de uso, item 5.3 | Lucas |
| D38 | "Reabrir para revisão" (estorno de BM aprovado ainda sem NF) gera nova revisão R01, R02…; a anterior fica guardada e sai da previsão e das pendências; BM com NF exige cancelar a NF antes | Testes de uso, item 6 | Lucas |
| D39 | Competência em seletores de mês e ano (Safari); separador de milhar automático desligado, exibição só pelos filtros brl/num/pct; máscara de valores no navegador sem cálculo | Testes de uso, itens 1 e 4 (BUG-001) | Lucas |
| D40 | Ajuda contextual centralizada em `core/glossario.py` e `{% ajuda "chave" %}` | Testes de uso, item 3 | Lucas |
| D41 | Amortização configurável por contrato: no faturamento (NF líquida; entrada com NF) ou no pagamento (NF cheia, desconto no recebimento; entrada com seguro garantia). Critério: regra por contrato + ajuste manual por BM | Lucas (a implementar na entrega 3) | Lucas |
| D28 | Impostos sobre faturamento e receita líquida ficam para a fase C, com alíquotas por empresa e por vigência (reforma tributária: CBS/IBS) | Lucas vai confirmar com o Fiscal | Lucas |

## Fora do escopo desta entrega
Notas fiscais e alocação BM → NF, títulos e recebimentos, previsão de caixa, custos realizados e comprometidos, EAC, aditivos e pleitos, anexos, integração com Omie, agente de IA da planilha de gastos.
