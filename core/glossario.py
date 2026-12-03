"""Textos de ajuda contextual (item 3 dos testes de uso). Uma definição por termo, usada em todas as telas
por {% ajuda "chave" %}. Os textos descrevem as regras implementadas — mudou a regra, muda aqui."""

GLOSSARIO = {
    "competencia": "Mês e ano de referência dos serviços medidos, independentemente da data de aprovação ou "
                   "faturamento. Ex.: serviços de novembro/2026 faturados em dezembro pertencem a 11/2026.",
    "residual_a_medir": "Valor do escopo contratual ainda não medido e aprovado (vigente − medido aprovado).",
    "saldo_a_faturar": "Valor que ainda deverá ser faturado pela empresa, considerando faturamento direto, "
                       "adiantamento e retenções (vigente próprio − NFs emitidas).",
    "amortizacao": "Compensação do adiantamento recebido anteriormente, descontada a cada medição.",
    "baseline": "Planejamento original aprovado, congelado, usado como referência para medir o desempenho.",
    "forecast": "Planejamento atualizado: NFs emitidas, BMs em andamento e projeções com as reprogramações.",
    "projecao_bm": "Estimativa do valor de uma medição futura. É abatida pelo BM do mês quando ele existir.",
    "a_faturar_bm": "Valor do BM aprovado que ainda não tem NF, por empresa faturadora. Pode ser faturado em "
                    "mais de uma NF.",
    "descontos_recebimento": "Valores descontados no pagamento da NF (impostos retidos, retenção, outros). "
                             "O valor a receber é a NF menos estes descontos.",
    "data_prevista_nf": "Quando a NF deste BM deve ser emitida. Vazio: dia padrão de emissão no mês da "
                        "competência. Muda a previsão de faturamento e de recebimento.",
    "saldo_a_receber": "Parte das NFs emitidas ainda não recebida (NF − descontos − recebimentos).",
    "recebimento": "Valor efetivamente recebido de uma NF. Pode ser parcial; correção só por estorno.",
    "revisao_bm": "Cada devolução do cliente ou reabertura gera uma nova revisão (R01, R02…). As anteriores "
                  "ficam guardadas para consulta e não contam na previsão.",
    "pendencias": "BMs aprovados ainda não faturados por completo e NFs com valor a receber.",
    "planejamento": "Quanto se espera faturar em cada mês. Edite a coluna Projeção do mês atual em diante; "
                    "BM aprovado e Faturado vêm dos BMs e das NFs e não se digitam aqui. Tudo é gravado ao salvar.",
    "programado": "BM aprovado ainda sem NF + BM em aprovação + projeções do mês atual em diante (a parte já "
                  "coberta pelo BM do mês não conta duas vezes).",
    "desvio_planejamento": "Só para meses encerrados: faturado − baseline (sem baseline, faturado − projeção). "
                           "Mês atual e futuros não têm desvio.",
    "motivo_reprogramacao": "Opcional. Fica no histórico junto com a data, o usuário e os valores anterior e novo.",
    "distribuir": "Divide o valor em partes iguais entre os meses marcados e soma ao que já está programado. "
                  "Vazio: distribui o saldo sem programação.",
    "reprogramar": "Move valor de um mês para outro (inclusive o não realizado de meses passados). "
                   "O histórico registra a origem e o destino.",
    # --- Compras × budget e Gestão de Custos (Fase 1) ---
    "budget_original": "Primeira versão do budget de compras do contrato (revisão 1). Fica guardada: nenhuma "
                       "revisão a apaga nem a altera.",
    "budget_vigente": "Versão do budget de compras em vigor (última revisão). Hoje a revisão importada com motivo "
                      "passa a valer; a aprovação pela Diretoria entra na Fase 2.",
    "variacao_budget": "Budget vigente − budget original.",
    "comprado_aprovado": "Pedidos aprovados no Omie, sem cancelados e reprovados, pelo valor com IPI e frete. Pedido "
                         "não é custo realizado: a NF de entrada entra na etapa de custos realizados.",
    "em_aprovacao_compras": "Pedidos ainda não aprovados no Omie (inclui os que vieram sem a coluna Situação da "
                            "Aprovação). Exposição financeira potencial.",
    "comprometido_compras": "Comprado aprovado + em aprovação. Acompanhamento gerencial, não custo apropriado.",
    "saldo_apos_aprovados": "Budget vigente − comprado aprovado, só com as compras previstas no budget do contrato. "
                            "Não é economia.",
    "saldo_com_pendencias": "Budget vigente − comprado aprovado − em aprovação, só com as compras previstas. "
                            "Negativo = acima do budget. Não é economia.",
    "pct_comprometido": "Comprometido previsto ÷ budget vigente. Referência: até 80% normal, de 80% a 95% atenção, "
                        "de 95% a 100% avaliar o restante, acima de 100% desvio. Consumo alto não é, sozinho, "
                        "desempenho ruim: depende do que ainda falta comprar.",
    "desvio_compras": "Quanto o comprometido previsto passou do budget (só o excesso).",
    "nao_previsto": "Compra em categoria sem budget no contrato (o contrato tem budget, mas não dessa categoria). "
                    "Não consome o budget de outros contratos.",
    "contrato_sem_budget": "Compras de contratos sem budget importado: aparecem nos totais, fora da comparação.",
    "budget_por_grupo": "A comparação por grupo só aparece quando todo o budget da categoria está detalhado por "
                        "grupo. Sem isso, o grupo mostra só o que foi comprado.",
    "empresa_compradora": "Empresa que emite os pedidos no Omie (lista controlada: hoje a I9TMG e, se houver, "
                          "empresas de faturamento direto). Uma importação por empresa e arquivo atualiza todos os "
                          "contratos.",
    "projeto_omie": "Projeto do Omie ligado ao contrato. A ligação fica salva, inclusive \"não importar\" "
                    "(ex.: Fábrica). Um contrato pode ter vários projetos.",
    "classificacao_compras": "Categoria (a do budget) e grupo (o que é o item) vêm de regras fixas sobre a descrição "
                             "do produto. A correção manual prevalece, nunca é sobrescrita e vale para o mesmo "
                             "produto nos próximos pedidos.",
    "pedido_ausente": "Pedido que não veio no último arquivo da mesma empresa compradora. Não é cancelado "
                      "automaticamente: confira no Omie.",
    "base_atualizada": "Última importação do Omie de cada empresa compradora. Verde: hoje. Vermelho: há dias sem "
                       "atualizar.",
}
