"""Previsão: separa faturado, BM aprovado, BM em aprovação e projeção, sem contar duas vezes."""
from datetime import date
from decimal import Decimal as D

from django.core.exceptions import PermissionDenied
from django.test import TestCase

from dominio import calculos as calc
from dominio.calculos import RegraViolada

from core.testes_base import montar
from faturamento import servicos
from faturamento import notas
from faturamento.models import Lancamento, NotaFiscal
from medicoes import servicos as bm


class Previsao(TestCase):
    def setUp(self):
        montar(self)

    def _bm_aprovado(self, competencia, medidas):
        b = bm.criar_bm(self.contrato, competencia, self.pcp)
        bm.salvar_avanco(b, medidas, self.pcp)
        bm.transicionar(b, "enviar_revisao", self.pcp)
        bm.transicionar(b, "enviar_cliente", self.gestor)
        return bm.transicionar(b, "aprovar", self.gestor)[0]

    def test_origens_e_substituicao_da_projecao(self):
        out, nov, dez = date(2026, 10, 1), date(2026, 11, 1), date(2026, 12, 1)
        Lancamento.objects.create(contrato=self.contrato, tipo="projecao", competencia=out, descricao="proj out",
                                  valor_nf=D("999"))
        Lancamento.objects.create(contrato=self.contrato, tipo="projecao", competencia=dez, descricao="proj dez",
                                  valor_nf=D("50000"), descontos=D("5000"))
        b1 = self._bm_aprovado(out, {self.itens["1.1"].pk: 50})  # 150.000 → líquido 105.000
        b2 = bm.criar_bm(self.contrato, nov, self.pcp)
        bm.salvar_avanco(b2, {self.itens["1.2"].pk: 10}, self.pcp)  # 10.000
        bm.transicionar(b2, "enviar_revisao", self.pcp)  # em aprovação
        linhas = {(l.origem, l.competencia): l for l in servicos.linhas_do_contrato(self.contrato)}
        self.assertIn(("projecao_substituida", out), linhas)  # out já tem BM
        self.assertEqual(linhas[("bm_aprovado", out)].faturamento, D("105000.00"))
        self.assertEqual(linhas[("bm_em_aprovacao", nov)].faturamento, D("7000.00"))
        self.assertEqual(linhas[("projecao", dez)].recebimento, D("45000.00"))
        # NF do BM lançada: o BM sai da previsão e vira faturado
        b1, _ = bm.transicionar(b1, "liberar", self.gestor)
        notas.emitir_nf(self.contrato, self.financeiro, empresa=self.empresa, valor=b1.liquido, competencia=out,
                        numero="123", alocacoes=[(b1, b1.liquido)])
        origens = [l.origem for l in servicos.linhas_do_contrato(self.contrato) if l.competencia == out]
        self.assertNotIn("bm_aprovado", origens)
        self.assertIn("faturado", origens)
        p = servicos.montar([self.contrato], out, 3)
        self.assertEqual(p.totais["faturado"][out], D("105000.00"))
        self.assertEqual(p.totais["bm_em_aprovacao"][nov], D("7000.00"))
        self.assertEqual(p.totais["projecao"][dez], D("50000.00"))
        self.assertEqual(p.totais["projecao"].get(out, 0), 0)  # substituída não soma

    def test_bm_abate_projecao_pelo_valor_e_rascunho_nao_abate(self):
        out = date(2026, 10, 1)
        Lancamento.objects.create(contrato=self.contrato, tipo="projecao", competencia=out, descricao="proj out",
                                  valor_nf=D("200000"), descontos=D("20000"))
        b = bm.criar_bm(self.contrato, out, self.pcp)
        bm.salvar_avanco(b, {self.itens["1.1"].pk: 50}, self.pcp)  # líquido 105.000
        # rascunho: a projeção vale inteira e o BM aparece só como informação
        origens = {l.origem: l for l in servicos.linhas_do_contrato(self.contrato)}
        self.assertEqual(origens["projecao"].faturamento, D("200000.00"))
        self.assertFalse(origens["bm_rascunho"].soma)
        self.assertEqual(servicos.montar([self.contrato], out, 1).totais["projecao"][out], D("200000.00"))
        # em aprovação: abate 105.000; a sobra de 95.000 fica no mês como a reprogramar
        bm.transicionar(b, "enviar_revisao", self.pcp)
        linhas = {l.origem: l for l in servicos.linhas_do_contrato(self.contrato)}
        self.assertEqual(linhas["projecao_substituida"].faturamento, D("105000.00"))
        self.assertFalse(linhas["projecao_substituida"].soma)
        self.assertEqual(linhas["projecao_a_reprogramar"].faturamento, D("95000.00"))
        self.assertEqual(linhas["projecao_a_reprogramar"].recebimento + linhas["projecao_substituida"].recebimento,
                         D("180000.00"))
        p = servicos.montar([self.contrato], out, 1)
        total = sum((p.totais[o].get(out, 0) for o, _ in servicos.ORIGENS), D("0"))
        self.assertEqual(total, D("200000.00"))  # 105.000 do BM + 95.000 a reprogramar: nada some

    def test_nf_so_para_bm_liberado(self):
        b = self._bm_aprovado(date(2026, 10, 1), {self.itens["1.1"].pk: 10})
        self.client.force_login(self.financeiro)
        dados = {"tipo": "faturado", "competencia": "2026-10", "valor_nf": "1000", "bm": b.pk, "numero_nf": "1"}
        dados["empresa"] = self.empresa.pk
        self.client.post(f"/faturamento/lancar/{self.contrato.pk}/", dados)
        self.assertFalse(b.alocacoes_nf.exists())  # aprovado, ainda não liberado
        bm.transicionar(b, "liberar", self.gestor)
        self.client.post(f"/faturamento/lancar/{self.contrato.pk}/", dados)
        self.assertEqual(b.alocacoes_nf.count(), 1)

    def test_data_de_recebimento_pela_condicao(self):
        # NF dia 25/11/2026 (quarta) + 15 dias = 10/12 (quinta); paga terça(1)/quinta(3) → 10/12
        self.assertEqual(servicos.data_recebimento(self.contrato, date(2026, 11, 1)), date(2026, 12, 10))
        self.assertEqual(servicos.data_recebimento(self.contrato, date(2026, 11, 1), date(2026, 11, 20)),
                         date(2026, 12, 8))

    def test_telas_e_permissoes(self):
        self.client.force_login(self.financeiro)
        self.assertEqual(self.client.get("/faturamento/").status_code, 200)
        self.assertEqual(self.client.get("/faturamento/?visao=recebimento&inicio=2026-11&meses=6").status_code, 200)
        # projeção não entra mais pelo "Lançar" da aba Faturamento (D44): só pela aba Planejamento
        self.client.post(f"/faturamento/lancar/{self.contrato.pk}/",
                         {"tipo": "projecao", "competencia": "2027-01", "valor_nf": "1.200.000,00"})
        self.assertFalse(Lancamento.objects.filter(contrato=self.contrato, tipo="projecao").exists())
        r = self.client.post(f"/faturamento/planejamento/{self.contrato.pk}/salvar/",
                             {"dados": '{"valores": {"2030-01": "1200000.00"}, "motivo": "Montagem"}'})
        self.assertEqual(r.status_code, 302)
        lanc = Lancamento.objects.get(contrato=self.contrato, tipo="projecao")
        self.assertEqual((lanc.valor_nf, lanc.competencia), (D("1200000.00"), date(2030, 1, 1)))
        self.assertEqual(self.client.get(f"/contratos/{self.contrato.pk}/?aba=faturamento").status_code, 200)
        self.assertEqual(self.client.get(f"/contratos/{self.contrato.pk}/?aba=planejamento").status_code, 200)
        self.client.post(f"/faturamento/planejamento/{self.contrato.pk}/salvar/",
                         {"dados": '{"valores": {"2030-01": "0"}}'})
        self.assertFalse(Lancamento.objects.filter(pk=lanc.pk).exists())
        self.client.force_login(self.pcp)
        self.assertEqual(self.client.get("/faturamento/").status_code, 403)


class NotasFiscais(TestCase):
    """Fase B: várias NFs por BM, faturamento parcial, NF cobrindo dois BMs, cancelamento (teste 3 do PRD)."""

    def setUp(self):
        montar(self)

    def _liberado(self, competencia, medidas):
        b = bm.criar_bm(self.contrato, competencia, self.pcp)
        bm.salvar_avanco(b, medidas, self.pcp)
        bm.transicionar(b, "enviar_revisao", self.pcp)
        bm.transicionar(b, "enviar_cliente", self.gestor)
        bm.transicionar(b, "aprovar", self.gestor)
        return bm.transicionar(b, "liberar", self.gestor)[0]

    def _nf(self, valor, alocacoes=None, numero=""):
        return notas.emitir_nf(self.contrato, self.financeiro, empresa=self.empresa, valor=D(valor),
                               competencia=date(2026, 10, 1), numero=numero, alocacoes=alocacoes)

    def test_bm_em_duas_nfs_cancelar_uma_recompoe_o_saldo(self):
        b = self._liberado(date(2026, 10, 1), {self.itens["1.1"].pk: 50})
        total = notas.saldo_a_faturar(b)
        self.assertEqual(total, b.liquido)
        nf1 = self._nf("60000", [(b, D("60000"))], "1")
        self._nf("40000", [(b, D("40000"))], "2")
        self.assertEqual(notas.saldo_a_faturar(b), total - D("100000"))
        saldo = [l for l in servicos.linhas_do_contrato(self.contrato) if l.origem == "bm_aprovado"]
        self.assertEqual(saldo[0].faturamento, total - D("100000"))  # o saldo segue na previsão
        notas.cancelar_nf(nf1, self.financeiro, "valor errado")
        self.assertEqual(notas.saldo_a_faturar(b), total - D("40000"))
        faturado = sum(l.faturamento for l in servicos.linhas_do_contrato(self.contrato) if l.origem == "faturado")
        self.assertEqual(faturado, D("40000.00"))

    def test_nf_acima_do_saldo_numero_repetido_e_bm_nao_liberado_sao_recusados(self):
        b = self._liberado(date(2026, 10, 1), {self.itens["1.1"].pk: 10})
        with self.assertRaises(RegraViolada):
            self._nf(b.liquido + 1, [(b, b.liquido + 1)])
        self._nf("1000", [(b, D("1000"))], "77")
        with self.assertRaises(RegraViolada):
            self._nf("1000", [(b, D("1000"))], "77")
        aberto = bm.criar_bm(self.contrato, date(2026, 11, 1), self.pcp)
        with self.assertRaises(RegraViolada):
            self._nf("10", [(aberto, D("10"))])

    def test_uma_nf_cobrindo_dois_bms(self):
        b1 = self._liberado(date(2026, 10, 1), {self.itens["1.1"].pk: 10})
        b2 = self._liberado(date(2026, 11, 1), {self.itens["1.1"].pk: 10})
        nf = self._nf(b1.liquido + b2.liquido, [(b1, b1.liquido), (b2, b2.liquido)], "500")
        self.assertEqual(nf.alocacoes.count(), 2)
        self.assertEqual(notas.saldo_a_faturar(b1) + notas.saldo_a_faturar(b2), D("0"))
        with self.assertRaises(RegraViolada):  # partes precisam somar o valor da NF
            self._nf("10", [(b1, D("5"))])

    def test_estorno_exige_cancelar_a_nf_antes(self):
        b = self._liberado(date(2026, 10, 1), {self.itens["1.1"].pk: 10})
        nf = self._nf("1000", [(b, D("1000"))])
        with self.assertRaises(RegraViolada):
            bm.transicionar(b, "estornar", self.gestor, "erro de medição")
        notas.cancelar_nf(nf, self.financeiro, "estorno do BM")
        bm.transicionar(b, "estornar", self.gestor, "erro de medição")

    def test_liberar_ja_registra_a_nf(self):
        b = bm.criar_bm(self.contrato, date(2026, 10, 1), self.pcp)
        bm.salvar_avanco(b, {self.itens["1.1"].pk: 10}, self.pcp)
        bm.transicionar(b, "enviar_revisao", self.pcp)
        bm.transicionar(b, "enviar_cliente", self.gestor)
        b, _ = bm.transicionar(b, "aprovar", self.gestor)
        self.client.force_login(self.gestor)
        self.client.post(f"/bms/{b.pk}/acao/", {"acao": "liberar", f"nf{self.bloco.pk}_numero": "900",
                                                f"nf{self.bloco.pk}_data": "2026-10-28"})
        b.refresh_from_db()
        self.assertEqual(b.status, "liberado")
        nf = NotaFiscal.objects.get(numero="900")
        self.assertEqual(nf.valor, b.liquido)  # valor em branco = valor a faturar
        self.assertEqual(nf.competencia, date(2026, 10, 1))
        # NF inválida desfaz a liberação inteira
        b2 = bm.criar_bm(self.contrato, date(2026, 11, 1), self.pcp)
        bm.salvar_avanco(b2, {self.itens["1.2"].pk: 5}, self.pcp)
        bm.transicionar(b2, "enviar_revisao", self.pcp)
        bm.transicionar(b2, "enviar_cliente", self.gestor)
        b2, _ = bm.transicionar(b2, "aprovar", self.gestor)
        self.client.post(f"/bms/{b2.pk}/acao/", {"acao": "liberar", f"nf{self.bloco.pk}_numero": "900"})
        b2.refresh_from_db()
        self.assertEqual(b2.status, "aprovado")


class PainelExecutivo(TestCase):
    """D32–D34: indicadores do painel, cobertura, versões congeladas e Realizado × Projetado."""

    def setUp(self):
        montar(self)

    def _liberado(self, competencia, medidas):
        b = bm.criar_bm(self.contrato, competencia, self.pcp)
        bm.salvar_avanco(b, medidas, self.pcp)
        for acao, quem in (("enviar_revisao", self.pcp), ("enviar_cliente", self.gestor), ("aprovar", self.gestor),
                           ("liberar", self.gestor)):
            b, _ = bm.transicionar(b, acao, quem)
        return b

    def test_identidade_de_conciliacao_do_saldo_a_faturar(self):
        from contratos.indicadores import indicadores
        from faturamento import painel
        notas.emitir_nf(self.contrato, self.financeiro, empresa=self.empresa, valor=D("500000"),
                        competencia=date(2026, 9, 1), tipo=NotaFiscal.Tipo.ADIANTAMENTO)
        b = self._liberado(date(2026, 10, 1), {self.itens["1.1"].pk: 50})
        notas.emitir_nf(self.contrato, self.financeiro, empresa=self.empresa, valor=b.liquido,
                        competencia=date(2026, 10, 1), alocacoes=[(b, b.liquido)])
        f = painel.financeiro_do_contrato(self.contrato, date(2026, 11, 1))
        ind = indicadores(self.contrato)
        residual_proprio = f.vigente_proprio - ind.medido  # BM só mediu item próprio
        self.assertEqual(f.saldo_a_faturar, f.vigente_proprio - f.faturado)
        self.assertEqual(f.saldo_a_faturar, residual_proprio - f.adiantamento_a_amortizar + f.retencoes_a_liberar)

    def test_cobertura_e_faturamento_direto_informado(self):
        from faturamento import painel
        b = self._liberado(date(2026, 10, 1), {self.itens["1.1"].pk: 50})
        Lancamento.objects.create(contrato=self.contrato, tipo="projecao", competencia=date(2026, 12, 1),
                                  descricao="BM futuro", valor_nf=D("300000"))
        f = painel.financeiro_do_contrato(self.contrato, date(2026, 11, 1))
        self.assertEqual(f.bm_aprovado_nao_faturado, b.liquido)
        self.assertEqual(f.programado, b.liquido + D("300000"))
        self.assertEqual(f.sem_programacao, f.saldo_a_faturar - f.programado)
        self.assertEqual(f.status_cobertura, "parcial")
        self.assertEqual((f.proximo_faturamento_mes, f.proximo_faturamento_valor), (date(2026, 11, 1), b.liquido))
        self.contrato.fd_saldo_a_realizar = D("1000")
        self.contrato.save()
        f2 = painel.financeiro_do_contrato(self.contrato, date(2026, 11, 1))
        self.assertEqual((f2.faturamento_direto, f2.fd_origem), (D("1000.00"), "informado"))
        self.assertEqual(f2.vigente_proprio, f2.vigente - D("1000"))

    def test_versao_congelada_nao_muda_e_so_uma_baseline(self):
        from django.core.exceptions import ValidationError
        from faturamento import painel
        Lancamento.objects.create(contrato=self.contrato, tipo="projecao", competencia=date(2026, 12, 1),
                                  descricao="BM futuro", valor_nf=D("300000"))
        v = painel.congelar(self.org, "R00", self.financeiro, "plano inicial", baseline=True)
        self.assertEqual(sum(l.faturamento for l in v.linhas.all()), D("300000.00"))
        with self.assertRaises(RegraViolada):
            painel.congelar(self.org, "R01", self.financeiro, baseline=True)
        with self.assertRaises(ValidationError):
            v.nome = "outro"
            v.save()
        from django.core.exceptions import PermissionDenied
        with self.assertRaises(PermissionDenied):  # pcp não congela previsão
            painel.congelar(self.org, "R09", self.pcp)

    def test_realizado_x_projetado_respeita_meses_futuros_e_reprogramacao(self):
        from faturamento import painel
        out, nov, dez = date(2026, 10, 1), date(2026, 11, 1), date(2026, 12, 1)
        proj = Lancamento.objects.create(contrato=self.contrato, tipo="projecao", competencia=out,
                                         descricao="BM out", valor_nf=D("200000"))
        Lancamento.objects.create(contrato=self.contrato, tipo="projecao", competencia=dez, descricao="BM dez",
                                  valor_nf=D("100000"))
        painel.congelar(self.org, "R00", self.financeiro, baseline=True)
        b = self._liberado(out, {self.itens["1.1"].pk: 50})  # 105.000 líquido
        notas.emitir_nf(self.contrato, self.financeiro, empresa=self.empresa, valor=b.liquido, competencia=out,
                        alocacoes=[(b, b.liquido)])
        proj.valor_nf = b.liquido  # a sobra foi reprogramada: a baseline não muda
        proj.save()
        d = painel.desempenho([self.contrato, self.outro], [out, nov, dez], hoje=nov)
        m_out, m_nov, m_dez = d.meses
        self.assertEqual((m_out.estado, m_nov.estado, m_dez.estado), ("encerrado", "em_andamento", "futuro"))
        self.assertEqual((m_out.baseline, m_out.realizado), (D("200000.00"), b.liquido))
        self.assertEqual(m_out.desvio, b.liquido - D("200000"))
        self.assertEqual(m_out.atingimento, calc.percentual(b.liquido, D("200000")))
        self.assertIsNone(m_dez.realizado)  # futuro não é desempenho negativo
        self.assertIsNone(m_dez.desvio)
        self.assertIsNone(m_nov.desvio)  # em andamento: só parcial
        self.assertEqual(m_dez.baseline_acum, D("300000.00"))
        self.assertEqual(d.por_contrato[0]["codigo"], "T-1")

    def test_tela_e_json_entregam_os_indicadores(self):
        self.client.force_login(self.financeiro)
        r = self.client.get("/faturamento/?inicio=2026-10&meses=3")
        self.assertEqual(r.status_code, 200)
        self.assertIn("saldo_a_faturar", r.context["finance_ui"])
        r = self.client.get("/faturamento/?inicio=2026-10&meses=3&formato=json")
        self.assertEqual(r.status_code, 200)
        dados = r.json()
        self.assertIn("pct_cobertura", dados)
        self.assertNotIn("custo_orcado", dados)  # margem e custo nunca vão no painel de faturamento
        self.client.force_login(self.pcp)
        self.assertEqual(self.client.get("/faturamento/?formato=json").status_code, 403)


class FluxoBMFaturamentoRecebimento(TestCase):
    """Testes de uso, entrega 2: BM aprovado → pendências → NF → recebimento, sem redigitar (itens 5 e 7)."""

    def setUp(self):
        montar(self)

    def _aprovado(self, competencia, medidas, liberar=True):
        b = bm.criar_bm(self.contrato, competencia, self.pcp)
        bm.salvar_avanco(b, medidas, self.pcp)
        for acao, quem in (("enviar_revisao", self.pcp), ("enviar_cliente", self.gestor), ("aprovar", self.gestor)):
            b, _ = bm.transicionar(b, acao, quem)
        if liberar:
            b, _ = bm.transicionar(b, "liberar", self.gestor)
        return b

    def test_bm_aprovado_aparece_nas_pendencias_por_etapa(self):
        a = self._aprovado(date(2026, 9, 1), {self.itens["1.1"].pk: 10}, liberar=False)
        grupos, _ = notas.pendencias([self.contrato])
        self.assertEqual([p.bm for p in grupos["aguardando_liberacao"]], [a])
        a, _ = bm.transicionar(a, "liberar", self.gestor)
        grupos, _ = notas.pendencias([self.contrato])
        self.assertEqual([p.bm for p in grupos["aguardando_nf"]], [a])
        notas.emitir_nf(self.contrato, self.financeiro, empresa=self.empresa, valor=D("1000"),
                        competencia=date(2026, 9, 1), alocacoes=[(a, D("1000"))])
        grupos, _ = notas.pendencias([self.contrato])
        self.assertEqual(grupos["parcial"][0].saldo, a.liquido - D("1000"))
        self.client.force_login(self.financeiro)
        r = self.client.get("/faturamento/pendencias/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, a.rotulo)
        self.client.force_login(self.pcp)
        self.assertEqual(self.client.get("/faturamento/pendencias/").status_code, 403)

    def test_nf_registrada_na_pagina_do_bm_com_valor_do_bm(self):
        a = self._aprovado(date(2026, 9, 1), {self.itens["1.1"].pk: 10})
        self.client.force_login(self.financeiro)
        self.client.post(f"/bms/{a.pk}/nf/", {f"nf{self.bloco.pk}_numero": "321", f"nf{self.bloco.pk}_data": "2026-09-28"})
        nf = NotaFiscal.objects.get(numero="321")
        self.assertEqual((nf.valor, nf.competencia), (a.liquido, date(2026, 9, 1)))
        self.assertEqual(notas.saldo_a_faturar(a), D("0"))

    def test_recebimento_parcial_estorno_e_cancelamento_bloqueado(self):
        a = self._aprovado(date(2026, 9, 1), {self.itens["1.1"].pk: 10})
        nf = notas.emitir_nf(self.contrato, self.financeiro, empresa=self.empresa, valor=a.liquido,
                             competencia=date(2026, 9, 1), descontos=D("100"), alocacoes=[(a, a.liquido)])
        r1 = notas.registrar_recebimento(nf, self.financeiro, data=date(2026, 10, 20), valor=D("1000"))
        nf.refresh_from_db()
        self.assertEqual(nf.saldo_a_receber, a.liquido - D("100") - D("1000"))
        with self.assertRaises(RegraViolada):  # acima do saldo
            notas.registrar_recebimento(nf, self.financeiro, data=date(2026, 10, 21), valor=nf.saldo_a_receber + 1)
        with self.assertRaises(RegraViolada):  # NF com recebimento não se cancela
            notas.cancelar_nf(nf, self.financeiro, "erro")
        from django.core.exceptions import PermissionDenied
        with self.assertRaises(PermissionDenied):  # gestor não dá baixa
            notas.registrar_recebimento(nf, self.gestor, data=date(2026, 10, 21), valor=D("1"))
        notas.estornar_recebimento(r1, self.financeiro, "lançado em duplicidade")
        nf.refresh_from_db()
        self.assertEqual(nf.saldo_a_receber, a.liquido - D("100"))
        notas.cancelar_nf(nf, self.financeiro, "agora pode")

    def test_previsao_e_painel_separam_recebido_e_a_receber_sem_duplicar(self):
        from faturamento import painel
        a = self._aprovado(date(2026, 9, 1), {self.itens["1.1"].pk: 10})
        nf = notas.emitir_nf(self.contrato, self.financeiro, empresa=self.empresa, valor=a.liquido,
                             competencia=date(2026, 9, 1), alocacoes=[(a, a.liquido)])
        notas.registrar_recebimento(nf, self.financeiro, data=date(2026, 10, 15), valor=D("1000"))
        linhas = servicos.linhas_do_contrato(self.contrato)
        fat = sum(l.faturamento for l in linhas if l.soma)
        rec = sum(l.recebimento for l in linhas if l.soma and l.origem in ("faturado", "recebido"))
        self.assertEqual(fat, a.liquido)  # o recebimento não entra de novo no faturamento
        self.assertEqual(rec, a.liquido)  # recebido + a receber = valor da NF
        f = painel.financeiro_do_contrato(self.contrato, date(2026, 11, 1))
        self.assertEqual((f.recebido, f.saldo_a_receber), (D("1000.00"), a.liquido - D("1000")))
        painel.congelar(self.org, "R00", self.financeiro, baseline=True)
        d = painel.desempenho([self.contrato, self.outro], [date(2026, 10, 1)], "recebimento", hoje=date(2026, 11, 1))
        self.assertEqual(d.meses[0].realizado, D("1000.00"))

    def test_data_prevista_da_nf_move_o_bm_na_previsao(self):
        a = self._aprovado(date(2026, 9, 1), {self.itens["1.1"].pk: 10})
        notas.definir_data_prevista(a, self.financeiro, date(2026, 11, 5))
        linha = next(l for l in servicos.linhas_do_contrato(self.contrato) if l.origem == "bm_aprovado")
        self.assertEqual(linha.competencia, date(2026, 11, 1))
        self.assertGreater(linha.data_recebimento, date(2026, 11, 5))
        from django.core.exceptions import PermissionDenied
        with self.assertRaises(PermissionDenied):
            notas.definir_data_prevista(a, self.pcp, None)


class PlanejamentoNoContrato(TestCase):
    """Aba Planejamento (D42–D44): grade, histórico, reprogramação e baseline por contrato."""

    def setUp(self):
        montar(self)
        self.hoje = date(2026, 12, 1)

    def _proj(self):
        return {l.competencia: l.valor_nf for l in Lancamento.objects.filter(contrato=self.contrato, tipo="projecao")}

    def test_grade_grava_so_o_que_mudou_com_historico(self):
        from faturamento import planejamento
        from faturamento.models import AlteracaoProjecao
        dez, jan, fev = date(2026, 12, 1), date(2027, 1, 1), date(2027, 2, 1)
        n = planejamento.salvar(self.contrato, self.gestor, {dez: D("2000000"), jan: D("1600000")}, hoje=self.hoje)
        self.assertEqual(n, 2)
        self.assertEqual(self._proj(), {dez: D("2000000.00"), jan: D("1600000.00")})
        self.assertEqual(Lancamento.objects.get(competencia=dez).bloco, self.bloco)  # empresa principal
        # mesma grade de novo: nada muda, nada vai para o histórico
        self.assertEqual(planejamento.salvar(self.contrato, self.gestor, {dez: D("2000000")}, hoje=self.hoje), 0)
        # reprogramar 400 mil de dez para fev, com motivo
        planejamento.salvar(self.contrato, self.gestor, {dez: D("1600000"), fev: D("400000")},
                            movimentos=[(dez, fev, D("400000"))], motivo="atraso do material", hoje=self.hoje)
        self.assertEqual(self._proj(), {dez: D("1600000.00"), jan: D("1600000.00"), fev: D("400000.00")})
        h = {a.competencia: a for a in AlteracaoProjecao.objects.filter(contrato=self.contrato, motivo="atraso do material")}
        self.assertEqual((h[dez].valor_anterior, h[dez].valor_novo, h[dez].competencia_relacionada, h[dez].papel),
                         (D("2000000.00"), D("1600000.00"), fev, "origem"))
        self.assertEqual((h[fev].valor_anterior, h[fev].valor_novo, h[fev].competencia_relacionada, h[fev].papel),
                         (D("0.00"), D("400000.00"), dez, "destino"))
        self.assertEqual(h[dez].usuario, self.gestor)
        with self.assertRaises(Exception):
            h[dez].delete()  # histórico só aceita inserção
        # zerar remove a projeção do mês
        planejamento.salvar(self.contrato, self.gestor, {fev: D("0")}, hoje=self.hoje)
        self.assertNotIn(fev, self._proj())

    def test_regras_da_grade(self):
        from faturamento import planejamento
        nov, dez = date(2026, 11, 1), date(2026, 12, 1)
        Lancamento.objects.create(contrato=self.contrato, tipo="projecao", competencia=nov, descricao="nov",
                                  valor_nf=D("1000000"), descontos=D("250000"), bloco=self.bloco)
        with self.assertRaises(RegraViolada):  # mês encerrado não recebe valor novo
            planejamento.salvar(self.contrato, self.gestor, {nov: D("1200000")}, hoje=self.hoje)
        with self.assertRaises(RegraViolada):
            planejamento.salvar(self.contrato, self.gestor, {dez: D("-1")}, hoje=self.hoje)
        with self.assertRaises(PermissionDenied):
            planejamento.salvar(self.contrato, self.pcp, {dez: D("1")}, hoje=self.hoje)
        # o não realizado de novembro pode ir para frente; os descontos acompanham a proporção
        planejamento.salvar(self.contrato, self.gestor, {nov: D("600000"), dez: D("400000")},
                            movimentos=[(nov, dez, D("400000"))], hoje=self.hoje)
        l = Lancamento.objects.get(competencia=nov)
        self.assertEqual((l.valor_nf, l.descontos), (D("600000.00"), D("150000.00")))
        self.assertEqual(planejamento.distribuir(D("100"), [date(2027, 1, 1), dez, date(2027, 2, 1)]),
                         {dez: D("33.33"), date(2027, 1, 1): D("33.33"), date(2027, 2, 1): D("33.34")})

    def test_baseline_por_contrato_pode_ser_refeita_e_vale_do_mes_seguinte(self):
        from django.utils import timezone
        from faturamento import painel, planejamento
        from faturamento.models import PrevisaoVersao
        jan, fev = date(2027, 1, 1), date(2027, 2, 1)
        planejamento.salvar(self.contrato, self.gestor, {jan: D("1000000"), fev: D("500000")}, hoje=self.hoje)
        with self.assertRaises(PermissionDenied):  # só a Diretoria congela (D42)
            painel.congelar_baseline(self.contrato, self.gestor)
        b0 = painel.congelar_baseline(self.contrato, self.diretoria)
        self.assertEqual((b0.nome, b0.baseline, b0.contrato), ("B0", True, self.contrato))
        PrevisaoVersao.objects.filter(pk=b0.pk).update(criada_em=timezone.make_aware(timezone.datetime(2026, 12, 15)))
        planejamento.salvar(self.contrato, self.gestor, {jan: D("700000"), fev: D("800000")}, hoje=self.hoje)
        with self.assertRaises(RegraViolada):  # refazer exige motivo
            painel.congelar_baseline(self.contrato, self.diretoria)
        b1 = painel.congelar_baseline(self.contrato, self.diretoria, "aditivo 01")
        PrevisaoVersao.objects.filter(pk=b1.pk).update(criada_em=timezone.make_aware(timezone.datetime(2027, 1, 20)))
        d = {m.mes: m for m in painel.desempenho([self.contrato], [jan, fev], hoje=date(2027, 2, 1)).meses}
        self.assertEqual(d[jan].baseline, D("1000000.00"))  # janeiro continua contra a B0
        self.assertEqual(d[fev].baseline, D("800000.00"))   # fevereiro já usa a B1
        self.assertIsNone(d[fev].desvio)                     # mês em andamento: sem desvio
        # grade: baseline por mês e nenhum desvio em mês futuro
        plan = painel.planejamento_do_contrato(self.contrato, hoje=self.hoje)
        linhas = {m["mes"]: m for m in plan["meses"]}
        self.assertTrue(plan["tem_baseline"])
        self.assertEqual(linhas[jan]["projecao"], D("700000.00"))
        self.assertTrue(all(m["desvio"] is None for m in plan["meses"] if m["mes"] >= self.hoje))
        self.assertEqual([v.nome for v in plan["baselines"]], ["B1", "B0"])

    def test_grade_nao_duplica_bm_nem_nf(self):
        from faturamento import painel, planejamento
        b = bm.criar_bm(self.contrato, date(2026, 12, 1), self.pcp)
        bm.salvar_avanco(b, {self.itens["1.1"].pk: 50}, self.pcp)
        bm.transicionar(b, "enviar_revisao", self.pcp)
        bm.transicionar(b, "enviar_cliente", self.gestor)
        b = bm.transicionar(b, "aprovar", self.gestor)[0]
        planejamento.salvar(self.contrato, self.gestor, {date(2026, 12, 1): b.liquido + D("100000")}, hoje=self.hoje)
        plan = painel.planejamento_do_contrato(self.contrato, hoje=self.hoje)
        dez = next(m for m in plan["meses"] if m["mes"] == date(2026, 12, 1))
        self.assertEqual((dez["bm_aprovado"], dez["situacao"]), (b.liquido, "bm_aprovado"))
        # programado = BM + só a sobra da projeção (a parte coberta pelo BM não conta duas vezes)
        self.assertEqual(plan["financeiro"].programado, b.liquido + D("100000.00"))

    def test_telas_e_permissoes(self):
        self.client.force_login(self.gestor)
        r = self.client.get(f"/contratos/{self.contrato.pk}/?aba=planejamento")
        self.assertContains(r, "Programação do faturamento")
        self.assertNotContains(r, "Congelar baseline")  # gestor não congela
        r = self.client.get(f"/faturamento/planejamento/{self.contrato.pk}/distribuir/?valor=100&mes=2027-01&mes=2027-02")
        self.assertEqual(r.json()["partes"], {"2027-01": "50.00", "2027-02": "50.00"})
        r = self.client.post(f"/faturamento/planejamento/{self.contrato.pk}/salvar/",
                             {"dados": '{"valores": {"2020-01": "10"}}'})  # mês encerrado: erro e grade preservada
        self.assertEqual(self.client.session.get(f"planejamento_{self.contrato.pk}"), '{"valores": {"2020-01": "10"}}')
        self.client.force_login(self.diretoria)
        self.assertContains(self.client.get(f"/contratos/{self.contrato.pk}/?aba=planejamento"), "Congelar baseline")
        self.client.force_login(self.obra)  # sem acesso a valores: nem tela nem gravação
        self.assertContains(self.client.get(f"/contratos/{self.contrato.pk}/?aba=planejamento"),
                            "não tem acesso aos valores")
        r = self.client.post(f"/faturamento/planejamento/{self.contrato.pk}/salvar/",
                             {"dados": '{"valores": {"2030-01": "10"}}'})
        self.assertEqual(r.status_code, 403)
        self.client.force_login(self.intruso)  # gestor de outro contrato
        self.assertEqual(self.client.get(f"/contratos/{self.contrato.pk}/?aba=planejamento").status_code, 404)
