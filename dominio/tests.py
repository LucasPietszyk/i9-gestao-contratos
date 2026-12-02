"""Testes das regras de cálculo (plano, seção 4). Rodam sem banco."""
from datetime import date
from decimal import Decimal as D
from unittest import TestCase

from dominio import calculos as c


class MedicaoPorItemTests(TestCase):
    def test_t01_bm_por_item_do_prd(self):
        item = D("2500000.00")
        anterior = c.valor_medido_item(c.CRITERIO_PERCENTUAL, 30, 0, item)
        atual = c.valor_medido_item(c.CRITERIO_PERCENTUAL, 15, 0, item)
        linha = c.LinhaBM(contratado=item, anterior=anterior, atual=atual)
        self.assertEqual(anterior, D("750000.00"))
        self.assertEqual(atual, D("375000.00"))
        self.assertEqual(linha.acumulado, D("1125000.00"))
        self.assertEqual(linha.residual, D("1375000.00"))
        self.assertEqual(linha.percentual_acumulado, D("45.00"))

    def test_medicao_por_quantidade(self):
        self.assertEqual(c.valor_medido_item(c.CRITERIO_QUANTIDADE, "2.5", "1234.56", 0), D("3086.40"))

    def test_bloqueia_medicao_acima_do_saldo(self):
        c.validar_saldo(c.CRITERIO_QUANTIDADE, 10, 6, 4)  # exatamente o saldo: ok
        with self.assertRaises(c.RegraViolada):
            c.validar_saldo(c.CRITERIO_QUANTIDADE, 10, 6, 5)
        with self.assertRaises(c.RegraViolada):
            c.validar_saldo(c.CRITERIO_PERCENTUAL, 0, 90, 15)
        with self.assertRaises(c.RegraViolada):
            c.validar_saldo(c.CRITERIO_PERCENTUAL, 0, 10, -1)

    def test_t04_aprovacao_parcial_registra_glosa(self):
        self.assertEqual(c.glosa(500000, 420000), D("80000.00"))
        with self.assertRaises(c.RegraViolada):
            c.glosa(500000, 500000.01)


class ValorLiquidoBMTests(TestCase):
    def test_bm1_josapar(self):
        r = c.resumo_bm(840000, 0, pct_retencao=5, pct_amortizacao=25, saldo_a_amortizar=6000000)
        self.assertEqual((r.retencao, r.amortizacao, r.liquido), (D("42000.00"), D("210000.00"), D("588000.00")))

    def test_bm10_josapar_bate_centavo_a_centavo(self):
        r = c.resumo_bm("1633816.77", "120694.08", 5, 25, saldo_a_amortizar="3000000")
        self.assertEqual(r.retencao, D("81690.84"))
        self.assertEqual(r.amortizacao, D("408454.19"))
        self.assertEqual(r.liquido, D("1022977.66"))

    def test_amortizacao_limitada_ao_saldo(self):
        self.assertEqual(c.amortizacao_adiantamento(1000000, 25, 100), D("100.00"))
        self.assertEqual(c.amortizacao_adiantamento(1000000, 25, -5), D("0.00"))

    def test_retencao_sobre_base_diferente_da_medicao(self):
        # Timac UN62: retenção de 10% só sobre o produto
        r = c.resumo_bm(1000, 0, 10, 0, 0, base_retencao=400)
        self.assertEqual(r.retencao, D("40.00"))


class ResiduaisTests(TestCase):
    def test_t02_exemplo_do_prd(self):
        r = c.residuais(10_000_000, 6_000_000, 4_500_000, 3_500_000)
        self.assertEqual((r.a_medir, r.medido_nao_faturado, r.a_faturar, r.a_receber),
                         (D("4000000.00"), D("1500000.00"), D("5500000.00"), D("1000000.00")))

    def test_t07_josapar_a_faturar_no_nome_da_i9tmg(self):
        valor = c.a_faturar_nome_proprio("6915021.91", 6_000_000, "3709805.68", "741961.13")
        self.assertEqual(valor, D("5366788.72"))

    def test_t08_josapar_fechamento(self):
        faturado = D("6000000.00") + D("9525785.33")
        a_faturar = D("5366788.72")
        self.assertEqual(faturado + a_faturar, D("24000000.00") - D("861670.55") - D("2245755.40"))
        self.assertEqual(faturado + a_faturar, D("20892574.05"))


class RecebimentoTests(TestCase):
    def test_t10_timac_un62_novembro(self):
        self.assertEqual(c.recebimento_liquido("2690172.08", pct_adiantamento=30, outros_descontos="95686.74"),
                         D("1787433.72"))

    def test_t12_dia_de_pagamento(self):
        # NF 25/11/2026 + 25 dias = 20/12 (domingo); cliente paga terça (1) e quinta (3)
        self.assertEqual(c.vencimento(date(2026, 11, 25), 25, [1, 3]), date(2026, 12, 22))

    def test_t13_faturamento_nao_e_recebimento(self):
        venc = c.vencimento(date(2026, 11, 25), 15)
        self.assertEqual((venc.year, venc.month), (2026, 12))


class CustoMargemTests(TestCase):
    def test_t03_eac_e_margem_do_prd(self):
        custo_final = c.eac(4_200_000, 2_100_000, 1_800_000)
        self.assertEqual(custo_final, D("8100000.00"))
        self.assertEqual(c.margem(10_000_000, custo_final), (D("1900000.00"), D("19.0")))
        self.assertEqual(c.margem(10_000_000, 7_500_000)[1], D("25.0"))

    def test_margem_da_carteira_nao_e_media(self):
        pares = [(10_000_000, 8_100_000), (1_000_000, 1_200_000)]
        self.assertEqual(c.margem_carteira(pares), D("15.5"))


class Blocos(TestCase):
    def test_bloco_proprio_e_direto(self):
        proprio = c.resumo_bloco(1000000, 5, 25, saldo_a_amortizar=2000000)
        direto = c.resumo_bloco(250000, 0, 0, 0, direto=True)
        self.assertEqual(proprio.a_receber, D("700000.00"))
        self.assertEqual(direto.a_receber, D("0.00"))
        r = c.consolidar([proprio, direto], desconto_direto=0)
        self.assertEqual((r.medicao, r.faturamento_direto, r.liquido), (D("1250000.00"), D("250000.00"), D("700000.00")))

    def test_josapar_retencao_sobre_total_equivale_a_bloco_direto_com_descontos(self):
        """Medição 1.000.000 com 200.000 de FD; retenção 5% e amortização 25% sobre o total."""
        antigo = c.resumo_bm(1000000, 200000, 5, 25, saldo_a_amortizar=6000000)
        blocos = [c.resumo_bloco(800000, 5, 25, 6000000), c.resumo_bloco(200000, 5, 25, 6000000, direto=True)]
        self.assertEqual(c.consolidar(blocos).liquido, antigo.liquido)



class PainelExecutivo(TestCase):
    def test_cobertura_do_exemplo_do_pedido(self):
        # saldo 10 mi; programado 0,5 + 1 + 7,5 = 9 mi → 1 mi sem programação, 90%
        sem, pct, status = c.cobertura(D("10000000"), D("9000000"))
        self.assertEqual((sem, pct, status), (D("1000000.00"), D("90.00"), "parcial"))

    def test_status_da_cobertura(self):
        self.assertEqual(c.cobertura(D("500"), D("500.40"))[2], "integral")  # tolerância de R$ 1
        self.assertEqual(c.cobertura(D("500"), D("0"))[2], "sem_programacao")
        self.assertEqual(c.cobertura(D("500"), D("800"))[2], "acima_do_saldo")
        self.assertEqual(c.cobertura(D("0"), D("0")), (D("0"), None, "sem_saldo"))

    def test_percentual_sem_divisao_por_zero(self):
        self.assertIsNone(c.percentual(D("10"), D("0")))
        self.assertEqual(c.percentual(D("1"), D("3")), D("33.33"))

    def test_desempenho_do_mes(self):
        self.assertEqual(c.desempenho(D("1000000"), D("850000")), (D("-150000.00"), D("-15.00"), D("85.00")))
        self.assertEqual(c.desempenho(D("0"), D("10"))[1:], (None, None))


class PlanejamentoDoContrato(TestCase):
    def test_distribuir_sem_perder_centavo(self):
        self.assertEqual(c.distribuir(D("100"), 3), [D("33.33"), D("33.33"), D("33.34")])
        self.assertEqual(c.distribuir(D("2000000"), 4), [D("500000.00")] * 4)
        self.assertEqual(sum(c.distribuir(D("880259.17"), 7)), D("880259.17"))
        self.assertEqual(c.distribuir(D("0.05"), 3), [D("0.02"), D("0.02"), D("0.01")])
        with self.assertRaises(c.RegraViolada):
            c.distribuir(D("10"), 0)

    def test_proporcional(self):
        # projeção de 1.000.000 com 250.000 de amortização passa a 1.200.000 → amortização 300.000
        self.assertEqual(c.proporcional(D("250000"), D("1200000"), D("1000000")), D("300000.00"))
        self.assertEqual(c.proporcional(D("10"), D("5"), D("0")), D("0.00"))
