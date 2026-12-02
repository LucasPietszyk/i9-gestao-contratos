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
}
