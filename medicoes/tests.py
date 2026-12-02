"""Regras do BM (plano, seção 6): fluxo, saldo, imutabilidade, revisões e permissões."""
from datetime import date
from decimal import Decimal
from io import BytesIO

from django.core.exceptions import PermissionDenied
from django.test import TestCase
from openpyxl import load_workbook

from core.testes_base import montar
from dominio.calculos import RegraViolada
from medicoes import servicos
from medicoes.models import BM

D = Decimal


class FluxoBM(TestCase):
    def setUp(self):
        montar(self)

    def _bm_aprovado(self, medidas, competencia=None, aceitos=None):
        bm = servicos.criar_bm(self.contrato, competencia or self.competencia, self.pcp)
        servicos.salvar_avanco(bm, medidas, self.pcp)
        servicos.transicionar(bm, "enviar_revisao", self.pcp)
        servicos.transicionar(bm, "enviar_cliente", self.gestor)
        bm, _ = servicos.transicionar(bm, "aprovar", self.gestor, aceitos=aceitos)
        return bm

    def test_t04_fluxo_completo_com_glosa(self):
        i = self.itens
        bm = self._bm_aprovado({i["1.1"].pk: 50, i["2.1"].pk: 2000}, aceitos={i["2.1"].pk: D("150000")})
        self.assertEqual(bm.status, BM.Status.PARCIAL)
        t = servicos.totais(bm)
        self.assertEqual(t.proposto, D("350000.00"))  # 150.000 + 200.000
        self.assertEqual(t.aceito, D("300000.00"))
        self.assertEqual(t.glosa, D("50000.00"))
        self.assertEqual(bm.medicao_aprovada, D("300000.00"))
        self.assertEqual(bm.retencao, D("15000.00"))
        self.assertEqual(bm.amortizacao, D("75000.00"))
        self.assertEqual(bm.liquido, D("210000.00"))
        item = bm.itens.get(item=i["2.1"])
        self.assertEqual(item.medida_aceita, D("1500"))  # medida aceita proporcional ao valor aceito
        bm, _ = servicos.transicionar(bm, "liberar", self.gestor)
        self.assertEqual(bm.status, BM.Status.LIBERADO)
        self.assertEqual([e.para_status for e in bm.eventos.all()],
                         ["rascunho", "revisao", "enviado", "parcial", "liberado"])

    def test_bloqueia_medicao_acima_do_saldo_e_nao_grava_nada(self):
        i = self.itens
        bm = servicos.criar_bm(self.contrato, self.competencia, self.pcp)
        with self.assertRaises(servicos.ErrosDeMedicao) as ctx:
            servicos.salvar_avanco(bm, {i["1.1"].pk: 30, i["2.1"].pk: 10001}, self.pcp)
        self.assertIn(i["2.1"].pk, ctx.exception.erros)
        self.assertEqual(servicos.totais(bm).proposto, D("0"))

    def test_saldo_considera_bms_anteriores(self):
        i = self.itens
        self._bm_aprovado({i["1.1"].pk: 70})
        bm2 = servicos.criar_bm(self.contrato, date(2026, 11, 1), self.pcp)
        with self.assertRaises(servicos.ErrosDeMedicao):
            servicos.salvar_avanco(bm2, {i["1.1"].pk: 31}, self.pcp)
        servicos.salvar_avanco(bm2, {i["1.1"].pk: 30}, self.pcp)

    def test_ultima_medicao_fecha_o_item_sem_centavos(self):
        i = self.itens
        self._bm_aprovado({i["1.2"].pk: D("33.33")})
        self._bm_aprovado({i["1.2"].pk: D("33.33")}, competencia=date(2026, 11, 1))
        bm3 = servicos.criar_bm(self.contrato, date(2026, 12, 1), self.pcp)
        servicos.salvar_avanco(bm3, {i["1.2"].pk: D("33.34")}, self.pcp)
        total = sum(bi.valor_atual for b in self.contrato.bms.all() for bi in b.itens.filter(item=i["1.2"]))
        self.assertEqual(total, D("100000.00"))

    def test_bm_aprovado_e_imutavel(self):
        bm = self._bm_aprovado({self.itens["1.1"].pk: 10})
        with self.assertRaises(RegraViolada):
            servicos.salvar_avanco(bm, {self.itens["1.1"].pk: 20}, self.pcp)
        self.assertEqual(bm.itens.get(item=self.itens["1.1"]).medida_atual, D("10"))

    def test_um_bm_aberto_por_contrato(self):
        servicos.criar_bm(self.contrato, self.competencia, self.pcp)
        with self.assertRaises(RegraViolada):
            servicos.criar_bm(self.contrato, date(2026, 11, 1), self.pcp)

    def test_edicao_simultanea_recusada(self):
        bm = servicos.criar_bm(self.contrato, self.competencia, self.pcp)
        servicos.salvar_avanco(bm, {self.itens["1.1"].pk: 10}, self.pcp, versao=0)
        with self.assertRaises(RegraViolada):
            servicos.salvar_avanco(bm, {self.itens["1.1"].pk: 12}, self.obra, versao=0)

    def test_devolucao_abre_nova_revisao_com_os_mesmos_avancos(self):
        bm = servicos.criar_bm(self.contrato, self.competencia, self.pcp)
        servicos.salvar_avanco(bm, {self.itens["1.1"].pk: 40}, self.pcp)
        servicos.transicionar(bm, "enviar_revisao", self.pcp)
        servicos.transicionar(bm, "enviar_cliente", self.gestor)
        with self.assertRaises(RegraViolada):
            servicos.transicionar(bm, "devolver", self.gestor, "")  # motivo obrigatório
        bm, nova = servicos.transicionar(bm, "devolver", self.gestor, "Cliente pediu revisar o projeto")
        self.assertEqual(bm.status, BM.Status.DEVOLVIDO)
        self.assertEqual((nova.numero, nova.revisao, nova.status), (1, 1, BM.Status.RASCUNHO))
        self.assertEqual(nova.itens.get(item=self.itens["1.1"]).medida_atual, D("40"))

    def test_estorno_so_do_ultimo_bm_e_gera_revisao(self):
        i = self.itens
        bm1 = self._bm_aprovado({i["1.1"].pk: 10})
        bm2 = self._bm_aprovado({i["1.1"].pk: 10}, competencia=date(2026, 11, 1))
        with self.assertRaises(RegraViolada):
            servicos.transicionar(bm1, "estornar", self.gestor, "erro")
        bm2, nova = servicos.transicionar(bm2, "estornar", self.gestor, "Valor lançado em duplicidade")
        self.assertEqual(bm2.status, BM.Status.ESTORNADO)
        self.assertEqual((nova.numero, nova.revisao), (2, 1))
        # o estornado deixa de contar no acumulado
        self.assertEqual(servicos.anteriores_por_item(nova)[i["1.1"].pk][0], D("10"))

    def test_amortizacao_limitada_ao_saldo_do_adiantamento(self):
        i = self.itens
        bm = self._bm_aprovado({i["2.1"].pk: 10000})  # 1.000.000 → 25% = 250.000
        self.assertEqual(bm.amortizacao, D("250000.00"))
        bm2 = self._bm_aprovado({i["1.1"].pk: 100, i["1.2"].pk: 100, i["3.1"].pk: 3}, competencia=date(2026, 11, 1))
        self.assertEqual(bm2.amortizacao, D("250000.00"))  # 25% de 1.000.000 = 250.000; saldo 250.000
        bm3 = servicos.criar_bm(self.contrato, date(2026, 12, 1), self.pcp)
        self.assertEqual(servicos.saldo_a_amortizar(bm3, self.bloco), D("0.00"))
        self.assertEqual(servicos.saldo_a_amortizar(bm3, self.bloco_fd), D("0.00"))  # direto usa o mesmo adiantamento

    def test_permissoes_do_fluxo(self):
        bm = servicos.criar_bm(self.contrato, self.competencia, self.pcp)
        with self.assertRaises(PermissionDenied):
            servicos.salvar_avanco(bm, {self.itens["1.1"].pk: 10}, self.financeiro)
        servicos.salvar_avanco(bm, {self.itens["1.1"].pk: 10}, self.obra)
        servicos.transicionar(bm, "enviar_revisao", self.obra)
        with self.assertRaises(PermissionDenied):
            servicos.transicionar(bm, "enviar_cliente", self.pcp)
        servicos.transicionar(bm, "enviar_cliente", self.gestor)
        with self.assertRaises(PermissionDenied):
            servicos.transicionar(bm, "aprovar", self.diretoria)  # resposta do cliente: só o gestor registra

    def test_bm_zerado_nao_sai_do_rascunho(self):
        bm = servicos.criar_bm(self.contrato, self.competencia, self.pcp)
        with self.assertRaises(RegraViolada):
            servicos.transicionar(bm, "enviar_revisao", self.pcp)


class TelasBM(TestCase):
    def setUp(self):
        montar(self)

    def test_telas_e_exportacao(self):
        self.client.force_login(self.pcp)
        r = self.client.post(f"/bms/novo/{self.contrato.pk}/", {"competencia": "2026-10"})
        bm = BM.objects.get(contrato=self.contrato)
        self.assertRedirects(r, f"/bms/{bm.pk}/")
        r = self.client.post(f"/bms/{bm.pk}/salvar/", {"versao": "0", f"m_{self.itens['1.1'].pk}": "12,5",
                                                       "desconto_direto": "0"})
        self.assertEqual(r.status_code, 302)
        bm.refresh_from_db()
        self.assertEqual(servicos.totais(bm).proposto, D("37500.00"))
        r = self.client.post(f"/bms/{bm.pk}/salvar/", {"versao": str(bm.versao), f"m_{self.itens['2.1'].pk}": "1.500"})
        self.assertEqual(r.status_code, 302)  # "1.500" no padrão brasileiro = mil e quinhentos
        self.assertEqual(bm.itens.get(item=self.itens["2.1"]).medida_atual, D("1500"))
        bm.refresh_from_db()
        r = self.client.post(f"/bms/{bm.pk}/salvar/", {"versao": str(bm.versao), f"m_{self.itens['1.1'].pk}": "120"})
        self.assertEqual(r.status_code, 400)
        self.assertContains(r, "saldo", status_code=400)
        for url in (f"/bms/{bm.pk}/", f"/bms/{bm.pk}/imprimir/", "/bms/", "/", f"/contratos/{self.contrato.pk}/?aba=itens",
                    f"/contratos/{self.contrato.pk}/?aba=bm", f"/contratos/{self.contrato.pk}/?aba=historico"):
            self.assertEqual(self.client.get(url).status_code, 200, url)
        r = self.client.get(f"/bms/{bm.pk}/xlsx/")
        self.assertEqual(r.status_code, 200)
        ws = load_workbook(BytesIO(r.content)).active
        self.assertIn("BOLETIM DE MEDIÇÃO Nº 01", ws["C5"].value)
        self.assertEqual(ws["B7"].value, "DESCRIÇÃO DO SERVIÇO")

    def test_bm_de_outro_contrato_da_404(self):
        bm = servicos.criar_bm(self.contrato, self.competencia, self.pcp)
        self.client.force_login(self.intruso)
        self.assertEqual(self.client.get(f"/bms/{bm.pk}/").status_code, 404)
        self.assertEqual(self.client.get(f"/bms/{bm.pk}/xlsx/").status_code, 404)
        self.assertEqual(self.client.post(f"/bms/{bm.pk}/acao/", {"acao": "enviar_revisao"}).status_code, 404)


class PreenchimentoEBlocos(TestCase):
    def setUp(self):
        montar(self)

    def _aprovar(self, bm):
        servicos.transicionar(bm, "enviar_revisao", self.pcp)
        servicos.transicionar(bm, "enviar_cliente", self.gestor)
        return servicos.transicionar(bm, "aprovar", self.gestor)[0]

    def test_lancar_por_acumulado_calcula_o_periodo(self):
        i = self.itens
        bm1 = servicos.criar_bm(self.contrato, self.competencia, self.pcp)
        servicos.salvar_avanco(bm1, {i["1.1"].pk: 40, i["2.1"].pk: 2500}, self.pcp, modo="acumulado")
        self._aprovar(bm1)
        bm2 = servicos.criar_bm(self.contrato, date(2026, 11, 1), self.pcp)
        servicos.salvar_avanco(bm2, {i["1.1"].pk: 70, i["2.1"].pk: 2500}, self.pcp, modo="acumulado",
                               observacoes={i["1.1"].pk: "Projeto 70% emitido"})
        b11 = bm2.itens.get(item=i["1.1"])
        self.assertEqual((b11.medida_atual, b11.valor_atual, b11.observacao), (D("30"), D("90000.00"), "Projeto 70% emitido"))
        self.assertEqual(bm2.itens.get(item=i["2.1"]).medida_atual, D("0"))
        with self.assertRaises(servicos.ErrosDeMedicao) as ctx:
            servicos.salvar_avanco(bm2, {i["1.1"].pk: 30}, self.pcp, modo="acumulado")
        self.assertIn("menor que o já medido", ctx.exception.erros[i["1.1"].pk])

    def test_bloco_direto_sem_recebimento_e_descontos_na_principal(self):
        i = self.itens
        bm = servicos.criar_bm(self.contrato, self.competencia, self.pcp)
        servicos.salvar_avanco(bm, {i["1.1"].pk: 100, i["3.1"].pk: 1}, self.pcp)  # 300.000 próprio + 200.000 direto
        bm = self._aprovar(bm)
        r = servicos.resumo_financeiro(bm)
        self.assertEqual((r.medicao, r.faturamento_direto), (D("500000.00"), D("200000.00")))
        # próprio: 300.000 − 5% − 25% ; direto: só os descontos (10.000 + 50.000) na NF da empresa principal
        self.assertEqual(r.liquido, D("150000.00"))
        self.assertEqual(dict(servicos.a_receber_por_empresa(bm)), {"Empresa A": D("150000.00")})
        self.assertEqual(bm.blocos_resumo.count(), 2)

    def test_duas_empresas_recebem_cada_uma_o_seu(self):
        from contratos.models import BlocoFaturamento
        b = BlocoFaturamento.objects.create(contrato=self.contrato, ordem=2, nome="Empresa B", empresa=self.empresa_b,
                                            valor_adiantamento=D("100000"), pct_amortizacao=D("15"), pct_retencao=D("5"))
        self.contrato.itens_vigentes().filter(codigo__startswith="2").update(bloco=b)
        i = self.itens
        bm = servicos.criar_bm(self.contrato, self.competencia, self.pcp)
        servicos.salvar_avanco(bm, {i["1.1"].pk: 100, i["2.1"].pk: 5000}, self.pcp)  # A 300.000 · B 500.000
        bm = self._aprovar(bm)
        rec = dict(servicos.a_receber_por_empresa(bm))
        self.assertEqual(rec["Empresa A"], D("210000.00"))   # 300.000 − 15.000 − 75.000 (amort. 25%)
        self.assertEqual(rec["Empresa B"], D("400000.00"))   # 500.000 − 25.000 − 75.000 (amort. 15%)
        self.assertEqual(bm.liquido, D("610000.00"))
        from medicoes.eventograma import montar as montar_ev
        ev = montar_ev(bm)
        self.assertEqual(sum(v[-1] for _, v in ev.receber), bm.liquido)

    def test_planilha_de_campo_ida_e_volta(self):
        from medicoes import planilha_campo
        i = self.itens
        bm = servicos.criar_bm(self.contrato, self.competencia, self.pcp)
        wb = load_workbook(BytesIO(planilha_campo.gerar(bm)))
        ws = wb["Preencher"]
        for r in range(7, ws.max_row + 1):
            if ws.cell(r, 1).value == i["2.1"].pk:
                ws.cell(r, 8).value = 1500
                ws.cell(r, 9).value = "1,5 t fabricadas"
        buf = BytesIO()
        wb.save(buf)
        buf.seek(0)
        buf.name = "campo.xlsx"
        self.client.force_login(self.pcp)
        r = self.client.post(f"/bms/{bm.pk}/planilha-de-campo/", {"arquivo": buf})
        self.assertEqual(r.status_code, 302)
        bi = bm.itens.get(item=i["2.1"])
        self.assertEqual((bi.medida_atual, bi.valor_atual, bi.observacao), (D("1500"), D("150000.00"), "1,5 t fabricadas"))
        self.assertEqual(self.client.get(f"/bms/{bm.pk}/planilha-de-campo/").status_code, 200)
        self.assertEqual(self.client.get(f"/bms/{bm.pk}/imprimir/").status_code, 200)

    def test_tela_em_modo_acumulado(self):
        i = self.itens
        self.client.force_login(self.pcp)
        bm = servicos.criar_bm(self.contrato, self.competencia, self.pcp)
        r = self.client.post(f"/bms/{bm.pk}/salvar/", {"versao": "0", "modo": "acumulado",
                                                       f"m_{i['1.1'].pk}": "25", f"o_{i['1.1'].pk}": "ok"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(bm.itens.get(item=i["1.1"]).medida_atual, D("25"))
        self.assertContains(self.client.get(f"/bms/{bm.pk}/"), "Onde o item está")



class Concorrencia(TestCase):
    """Item 11 da auditoria: um BM em andamento por contrato, garantido também pelo banco."""

    def setUp(self):
        montar(self)

    def test_banco_recusa_segundo_bm_aberto(self):
        from django.db import IntegrityError, transaction
        servicos.criar_bm(self.contrato, date(2026, 10, 1), self.pcp)
        with self.assertRaises(IntegrityError), transaction.atomic():
            BM.objects.create(contrato=self.contrato, numero=99, competencia=date(2026, 11, 1))

    def test_estorno_abre_revisao_sem_violar_a_regra(self):
        b = servicos.criar_bm(self.contrato, date(2026, 10, 1), self.pcp)
        servicos.salvar_avanco(b, {self.itens["1.1"].pk: 10}, self.pcp)
        servicos.transicionar(b, "enviar_revisao", self.pcp)
        servicos.transicionar(b, "enviar_cliente", self.gestor)
        _, nova = servicos.transicionar(b, "devolver", self.gestor, "ajustar quantidades")
        self.assertEqual(nova.status, BM.Status.RASCUNHO)
        self.assertEqual(self.contrato.bms.filter(status__in=BM.ABERTOS).count(), 1)


from unittest import skipUnless  # noqa: E402

from django.db import connection  # noqa: E402
from django.test import TransactionTestCase  # noqa: E402


@skipUnless(connection.vendor == "postgresql", "trava de linha só existe no PostgreSQL")
class ConcorrenciaPostgres(TransactionTestCase):
    """Dois pedidos simultâneos de 'novo BM': um cria, o outro recebe mensagem (nunca erro 500)."""

    def setUp(self):
        montar(self)

    def test_dois_cliques_simultaneos(self):
        import threading
        from django.db import connections
        barreira, resultados = threading.Barrier(2), []

        def abrir():
            try:
                barreira.wait()
                servicos.criar_bm(self.contrato, date(2026, 10, 1), self.pcp)
                resultados.append("criado")
            except RegraViolada:
                resultados.append("recusado")
            except Exception as e:  # noqa: BLE001
                resultados.append(type(e).__name__)
            finally:
                connections.close_all()

        threads = [threading.Thread(target=abrir) for _ in range(2)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(sorted(resultados), ["criado", "recusado"])
        self.assertEqual(BM.objects.filter(contrato=self.contrato).count(), 1)


class CompetenciaEmQualquerNavegador(TestCase):
    """BUG-001: no Safari o campo type=month virava texto e o BM não era criado."""

    def setUp(self):
        montar(self)
        self.client.force_login(self.pcp)

    def test_parser_aceita_seletores_iso_e_digitado(self):
        from core.formularios import competencia
        self.assertEqual(competencia({"competencia_mes": "11", "competencia_ano": "2026"}), date(2026, 11, 1))
        self.assertEqual(competencia({"competencia": "2026-11"}), date(2026, 11, 1))
        self.assertEqual(competencia({"competencia": "11/2026"}), date(2026, 11, 1))
        self.assertIsNone(competencia({"competencia": "novembro"}))
        self.assertIsNone(competencia({"competencia_mes": "13", "competencia_ano": "2026"}))

    def test_cria_bm_pelos_seletores_de_mes_e_ano(self):
        r = self.client.post(f"/bms/novo/{self.contrato.pk}/", {"competencia_mes": "11", "competencia_ano": "2026"})
        bm_novo = BM.objects.get(contrato=self.contrato)
        self.assertEqual(bm_novo.competencia, date(2026, 11, 1))
        self.assertRedirects(r, f"/bms/{bm_novo.pk}/")
        self.assertEqual(self.client.get(f"/bms/{bm_novo.pk}/").status_code, 200)  # grava e abre

    def test_tela_mostra_seletores_com_mes_atual_e_texto_de_ajuda(self):
        from django.utils import timezone
        r = self.client.get(f"/contratos/{self.contrato.pk}/?aba=bm")
        html = r.content.decode()
        self.assertIn('name="competencia_mes"', html)
        self.assertNotIn('type="month"', html)
        self.assertIn("Competência da medição", html)
        self.assertIn("Informe o mês e o ano de referência dos serviços medidos.", html)
        hoje = timezone.localdate()
        self.assertIn(f'<option value="{hoje.year}" selected>', html)

    def test_erro_preserva_a_competencia_escolhida(self):
        servicos.criar_bm(self.contrato, date(2026, 10, 1), self.pcp)  # já há BM aberto: a criação falha
        self.client.post(f"/bms/novo/{self.contrato.pk}/", {"competencia_mes": "3", "competencia_ano": "2027"})
        html = self.client.get(f"/contratos/{self.contrato.pk}/?aba=bm").content.decode()
        self.assertNotIn('name="competencia_mes"', html)  # com BM aberto o formulário nem aparece
        self.assertIn("em andamento", html)


class RevisaoDeBM(TestCase):
    """Testes de uso, item 6: revisões preservam o histórico e não duplicam o faturamento."""

    def setUp(self):
        montar(self)

    def _ate(self, b, *acoes):
        quem = {"enviar_revisao": self.pcp}
        for a in acoes:
            b, nova = servicos.transicionar(b, a, quem.get(a, self.gestor), "motivo do teste" if a in ("devolver", "estornar") else "")
            b = nova or b
        return b

    def test_reabrir_bm_aprovado_nao_faturado_gera_revisao_sem_duplicar(self):
        from faturamento import notas
        from faturamento import servicos as fat
        b = servicos.criar_bm(self.contrato, date(2026, 10, 1), self.pcp)
        servicos.salvar_avanco(b, {self.itens["1.1"].pk: 10}, self.pcp)
        b = self._ate(b, "enviar_revisao", "enviar_cliente", "aprovar")
        r1 = self._ate(b, "estornar")  # "Reabrir para revisão"
        self.assertEqual((r1.revisao, r1.status), (1, BM.Status.RASCUNHO))
        b.refresh_from_db()
        self.assertEqual(b.status, BM.Status.ESTORNADO)
        grupos, _ = notas.pendencias([self.contrato])
        self.assertFalse(any(grupos.values()))  # saiu da fila de faturamento
        servicos.salvar_avanco(r1, {self.itens["1.1"].pk: 12}, self.pcp)
        r1 = self._ate(r1, "enviar_revisao", "enviar_cliente", "aprovar")
        linhas = [l for l in fat.linhas_do_contrato(self.contrato) if l.origem == "bm_aprovado"]
        self.assertEqual(len(linhas), 1)  # um único lançamento para a medição
        self.assertEqual(linhas[0].ref.pk, r1.pk)

    def test_pagina_mostra_revisoes_com_motivo(self):
        b = servicos.criar_bm(self.contrato, date(2026, 10, 1), self.pcp)
        servicos.salvar_avanco(b, {self.itens["1.1"].pk: 10}, self.pcp)
        b = self._ate(b, "enviar_revisao", "enviar_cliente")
        r1 = self._ate(b, "devolver")
        self.client.force_login(self.gestor)
        html = self.client.get(f"/bms/{r1.pk}/").content.decode()
        self.assertIn("Revisões deste BM", html)
        self.assertIn("R00", html)
        self.assertIn("R01", html)
        self.assertIn("motivo do teste", html)
        self.assertIn("ajuda-icone", html)

    def test_botao_de_reabrir_tem_nome_claro(self):
        b = servicos.criar_bm(self.contrato, date(2026, 10, 1), self.pcp)
        servicos.salvar_avanco(b, {self.itens["1.1"].pk: 10}, self.pcp)
        b = self._ate(b, "enviar_revisao", "enviar_cliente", "aprovar")
        self.client.force_login(self.gestor)
        self.assertContains(self.client.get(f"/bms/{b.pk}/"), "Reabrir para revisão")
