"""Etapa 4a: budget de compras × pedidos do Omie. Planilhas fictícias no mesmo layout dos arquivos reais."""
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from openpyxl import Workbook

from core.testes_base import montar, usuario
from contratos.models import ContratoMembro
from custos import importacao
from custos.models import ImportacaoOmie, ItemPedido, PedidoCompra, ProjetoOmie, SugestaoCategoria
from custos.servicos import resumo
from dominio.calculos import RegraViolada

D = Decimal


def xlsx(linhas):
    wb = Workbook()
    ws = wb.active
    for l in linhas:
        ws.append(l)
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def budget_ficticio(total_resumo=12000, icamento_resumo=900):
    """Resumo no topo + seções 1 a 6, como a aba "Budget Passado Compras"."""
    return xlsx([
        [None],
        ["RESUMO DO BUDGET"],
        ["CATEGORIA", None, None, "BUDGET COMPRA (R$)", "% DO BUDGET"],
        ["Aço (matéria-prima)", None, None, 1500, 0.1],
        ["Componentes (itens comerciais)", None, None, 5000, 0.4],
        ["Equipamentos de içamento", None, None, icamento_resumo, 0.05],
        ["Locações", None, None, 300, 0.02],
        ["TOTAL GERAL DO BUDGET", None, None, total_resumo, 1],
        [None],
        ["1. EQUIPAMENTOS – FOLHAS EQUIPAMENTO 1 E 2 (AÇO, USINAGEM, COMPONENTES E PINTURA)"],
        ["ITEM", "DESCRIÇÃO DO EQUIPAMENTO", "QTD.", "UN.", "PESO COMPRA (kg)", "AÇO (R$)", "USINAGEM (R$)",
         "PESO P/ COTAÇÃO PINTURA (kg)", "PINTURA (R$)"],
        [1, "EQUIPAMENTO 1 – TRANSPORTE", "Incluir?", "S", 150, 1500, 200, 150, 750],
        ["1.1", "TRANSPORTADOR A", 1, "PÇ", 100, 1000, 200, 100, 500],
        ["1.2", "SILO B", 1, "PÇ", 50, 500.004, 0, 50, 250],
        ["1.3", "ITEM FORA", 0, "PÇ", 0, 0, 0, 0, 0],
        ["TOTAL EQUIPAMENTOS", None, None, None, 150, 1500, 200, 150, 750],
        [None],
        ["2. COMPONENTES – VALOR DE AQUISIÇÃO DO COMERCIAL"],
        ["ITEM", "EQUIPAMENTO / COMPONENTE", "QTD.\n(total)", "UN.", "BUDGET COMPRA (R$)"],
        [1, "EQUIPAMENTO 1 – TRANSPORTE"],
        ["1.1", "TRANSPORTADOR A", 1, "PÇ", 3000],
        ["1.1.1", "MOTORREDUTOR", 1, "PÇ", 2000],
        ["1.1.2", "CORREIA", "22", "M", 1000.005],
        ["1.1.3", "pintura de campo", 1, "", 400],
        ["1.1.4", "SEM VALOR", 0, "", 0],
        [2, "EQUIPAMENTO 2 – ELÉTRICA / EQUIPAMENTO", None, None, 1000],
        ["2.1", "PAINEL", 1, "PÇ", 1000],
        [None],
        ["3. MONTAGEM – MÃO DE OBRA E DESPESAS DE CAMPO"],
        ["ITEM", "DESCRIÇÃO", "BUDGET COMPRA (R$)"],
        ["3.1", "Dias de equipe – MO direta c/ encargos", 2000],
        ["3.2", "Desp. com hospedagem", 500],
        ["3.3", "Calculo estrutural", 100],
        ["3.4", None, 0],
        ["SUBTOTAL – MONTAGEM"],
        [None],
        ["4. EQUIPAMENTOS DE IÇAMENTO"],
        ["ITEM", "DESCRIÇÃO", "BUDGET COMPRA (R$)"],
        ["4.1", "Caminhão Munck", 600],
        [None],
        ["5. LOCAÇÕES"],
        ["ITEM", "DESCRIÇÃO", "BUDGET COMPRA (R$)"],
        ["5.1", "PTA", 300],
        [None],
        ["6. FRETE / LOGÍSTICA"],
        ["ITEM", "DESCRIÇÃO", "BUDGET COMPRA (R$)"],
        ["6.1", "Frete", 250],
    ])


CAB_PEDIDO = ["Situação", "Situação da Aprovação", "Número", "Fornecedor (Nome Fantasia)", "Valor Total do Pedido",
              "Etapa", "Previsão de Entrega", "Categoria", "Comprador", "Projeto", "Fornecedor (Razão Social)",
              "Fornecedor (CNPJ/CPF)", "Inclusão", "Data da Aprovação"]


def pedidos_ficticios(valor_101=1000, extra=()):
    linhas = [[None, None, "EMPRESA COMPRADORA LTDA - Compras, Estoque e Produção - Pedidos de Compra"],
              [None, None, "Emitido por teste em 03/12/2026 13:38"], CAB_PEDIDO,
              ["Aguardando entrega", "Aprovado", 101.0, "AÇOS FICTÍCIOS", valor_101, "Aprovação",
               datetime(2026, 11, 20), "2.2.10 Máquinas", "Ana", "T1_Obra_Teste", "Aços Fictícios Ltda",
               "11.111.111/0001-11", datetime(2026, 11, 1, 10, 0), datetime(2026, 11, 2, 9, 0)],
              ["Aguardando entrega", "Aprovação Não Solicitada", 102.0, "MOTORES FICTÍCIOS", 500, "Pedido de Compra",
               datetime(2027, 1, 10), "2.2.07 Insumo", "Ana", "T1_Obra_Teste", "Motores Fictícios SA",
               "22.222.222/0001-22", datetime(2026, 11, 3), None],
              ["Cancelado", "Aprovado", 103.0, "AÇOS FICTÍCIOS", 9999, "Aprovação", datetime(2027, 1, 10),
               "", "Ana", "T1_Obra_Teste", "Aços Fictícios Ltda", "11.111.111/0001-11", None, None],
              ["Aguardando entrega", "Aprovado", 104.0, "OUTRA OBRA", 700, "Aprovação", datetime(2027, 1, 10),
               "", "Ana", "Projeto_Desconhecido", "Outra", "", None, None],
              ["Aguardando entrega", "Aprovado", 105.0, "SEM PROJETO", 50, "Aprovação", None, "", "", None, "", "",
               None, None]]
    return xlsx(linhas + [list(e) for e in extra])


CAB_ITEM = ["Operação", "Situação", "Situação da Aprovação", "Previsão de Entrega (completa)",
            "Fornecedor (Nome Fantasia)", "Pedido de Compra", "Descrição do Produto (completa)", "Unidade",
            "Quantidade", "Quantidade Recebida", "Total de Mercadoria", "Total da Nota Fiscal", "Projeto",
            "Código do Produto", "Fornecedor (CNPJ/CPF)"]


def itens_ficticios():
    """Relatório por previsão de entrega, expandido (uma linha por item, com linhas de total no meio)."""
    return xlsx([
        ["EMPRESA COMPRADORA LTDA - Pedidos de Compra e Importação de Mercadorias - Por Previsão de Entrega"],
        CAB_ITEM,
        ["Compra", "Aguardando entrega", "Aprovado", datetime(2026, 11, 20), "AÇOS FICTÍCIOS", "000101",
         "CHAPA ASTM A36 6,35MM", "KG", 800, 0, 700, 760, "T1_Obra_Teste", "CH635", "11.111.111/0001-11"],
        ["Compra", "Aguardando entrega", "Aprovado", datetime(2026, 11, 20), "AÇOS FICTÍCIOS", "000101",
         "PARAFUSO M16", "PC", 100, 100, 220, 240, "T1_Obra_Teste", "PF16", "11.111.111/0001-11"],
        ["Total 20/11/2026", None, None, None, None, None, None, None, None, None, 920, 1000, None, None, None],
    ])


CAB_PIVOT = ["Previsão de Entrega (completa)", "Fornecedor (Nome Fantasia)", "Pedido de Compra",
             "Descrição do Produto (completa)", "Unidade", "CNPJ/CPF", "Descrição do Produto", "Código do Produto",
             "Projeto", "Comprador", "Data de Inclusão (completa)", "Quantidade", "Total de Mercadoria",
             "Valor do IPI", "Valor Total da Compra/Importação", "Valor Unitário", "Item"]


def pivot_ficticio(qtd_luva=10):
    """Relatório por previsão de entrega exportado como tabela dinâmica: grupo só na 1ª linha, sem Situação."""
    return xlsx([
        ["Pedidos por Previsão de Entrega"],
        CAB_PIVOT,
        ["10/11/2026", "AÇOS FICTÍCIOS", "201", "1-CH - CHAPA 1/4POL ASTM A36", "KG", "11.111.111/0001-11",
         "CHAPA 1/4POL ASTM A36", "1-CH", "T1_Obra_Teste", "Ana", "01/11/2026", 500, 4000, 0, 4000, 8, 1],
        ["", "", "", "1-PF - PARAFUSO SEXTAVADO M12", "PC", "11.111.111/0001-11", "PARAFUSO SEXTAVADO M12",
         "1-PF", "T1_Obra_Teste", "Ana", "01/11/2026", 100, 200, 20, 220, 2, 2],
        ["", "EPI FICTÍCIO", "202", "1-LV - LUVA VAQUETA", "PR", "33.333.333/0001-33", "LUVA VAQUETA", "1-LV",
         "T1_Montagem_Obra", "Ana", "02/11/2026", qtd_luva, 300, 0, 300, 30, 1],
        ["12/11/2026", "SERVIÇOS FICTÍCIOS", "203", "1-SV - OUTROS SERVICOS DE TERCEIROS", "UN",
         "44.444.444/0001-44", "OUTROS SERVICOS DE TERCEIROS", "1-SV", "T1_Obra_Teste", "N/D", "03/11/2026",
         1, 900, 0, 900, 900, 1],
        ["", "", "204", "1-AL - ALUGUEL DE IMOVEIS", "UN", "44.444.444/0001-44", "ALUGUEL DE IMOVEIS", "1-AL",
         "Fábrica", "N/D", "03/11/2026", 1, 1000, 0, 1000, 1000, 1],
        ["", "", "205", "1-CF - CAFE", "UN", "44.444.444/0001-44", "CAFE", "1-CF", "N/D", "N/D", "03/11/2026",
         1, 50, 0, 50, 50, 1],
        ["Total geral", "", "", "", "", "", "", "", "", "", "", 613, 6450, 20, 6470, 0, 7],
    ])


class ImportacaoBudget(TestCase):
    def setUp(self):
        montar(self)

    def test_layout_categorias_e_soma_das_linhas(self):
        p = importacao.ler_budget(budget_ficticio())
        self.assertEqual(p["erros"], [])
        cats = {(l["codigo"], l["categoria"]): D(l["valor"]) for l in p["linhas"]}
        self.assertEqual(cats[("1.1", "aco")], D("1000.00"))
        self.assertEqual(cats[("1.1", "usinagem")], D("200.00"))
        self.assertEqual(cats[("1.2", "pintura")], D("250.00"))
        self.assertNotIn(("1.2", "usinagem"), cats)  # zero fica fora
        self.assertEqual(cats[("1.1.1", "componentes")], D("2000.00"))
        self.assertEqual(cats[("1.1.2", "componentes")], D("1000.01"))  # cada linha arredonda em centavos
        self.assertEqual(cats[("1.1.3", "pintura")], D("400.00"))  # serviço de pintura dentro de componentes
        self.assertEqual(cats[("2.1", "eletrica")], D("1000.00"))  # equipamento "ELÉTRICA"
        self.assertEqual(cats[("3.1", "montagem_mo")], D("2000.00"))
        self.assertEqual(cats[("3.2", "montagem_despesas")], D("500.00"))
        self.assertEqual(cats[("3.3", "engenharia")], D("100.00"))
        self.assertEqual(cats[("4.1", "icamento")], D("600.00"))
        self.assertEqual(cats[("5.1", "locacoes")], D("300.00"))
        self.assertEqual(cats[("6.1", "frete")], D("250.00"))
        self.assertNotIn("1.1", {l["codigo"] for l in p["linhas"] if l["origem"] == "componentes"})  # pacote fora
        self.assertEqual(sum(cats.values()), D("10600.01"))
        self.assertEqual(D(p["total_resumo"]), D("12000.00"))
        # resumo × linhas: içamento 900 × 600 e componentes 5000 × 4400,01; locações 300 = 300
        self.assertTrue(any("içamento" in a and "300,00" in a for a in p["avisos"]))
        self.assertTrue(any(a.startswith("Resumo da planilha: Componentes") for a in p["avisos"]))
        self.assertFalse(any("Locações" in a for a in p["avisos"]))
        self.assertTrue(any("2.1" not in a and "1.1: total informado" in a for a in p["avisos"]))  # 3000 × 3400,01

    def test_gravar_exige_justificativa_e_revisao(self):
        p = importacao.ler_budget(budget_ficticio())
        with self.assertRaises(RegraViolada):
            importacao.gravar_budget(self.contrato, p, " ", self.gestor)
        orc = importacao.gravar_budget(self.contrato, p, "Vale a soma das linhas", self.gestor, "b.xlsx")
        self.assertEqual(orc.total_linhas, D("10600.01"))
        self.assertEqual(orc.diferenca_resumo, D("1399.99"))
        self.assertEqual(orc.linhas.count(), len(p["linhas"]))
        p2 = importacao.ler_budget(budget_ficticio(total_resumo=0))
        with self.assertRaises(RegraViolada):  # revisão sem motivo
            importacao.gravar_budget(self.contrato, p2, "", self.gestor)
        orc2 = importacao.gravar_budget(self.contrato, p2, "Revisão de escopo", self.gestor)
        self.assertEqual(orc2.numero, 2)
        self.assertEqual(list(self.contrato.orcamentos_compras.filter(vigente=True)), [orc2])

    def test_planilha_de_outro_layout_e_erro(self):
        p = importacao.ler_budget(xlsx([["Código", "Descrição", "Valor"], ["1", "x", 10]]))
        self.assertTrue(p["erros"])
        with self.assertRaises(RegraViolada):
            importacao.gravar_budget(self.contrato, p, "x", self.gestor)


class ImportacaoPedidos(TestCase):
    def setUp(self):
        montar(self)
        self.contrato.codigo = "T1"
        self.contrato.save()

    def _importar(self, arquivo, escolha=None, empresa=None):
        dados = importacao.ler_pedidos(arquivo)
        self.assertEqual(dados["erros"], [])
        proj, _ = importacao.resumo_projetos(dados)
        vinc = importacao.vinculos_projetos(self.org, proj.keys(), [self.contrato, self.outro])
        mapa = {p: c for p, (c, _) in vinc.items()}
        mapa.update(escolha or {})
        cont = importacao.gravar_pedidos(self.org, dados, empresa or dados["empresa"] or "EMPRESA COMPRADORA LTDA",
                                         mapa, self.gestor, "arquivo.xlsx")
        return dados, cont

    def test_por_pedido_liga_pelo_codigo_e_nao_duplica(self):
        dados, cont = self._importar(pedidos_ficticios())
        self.assertEqual(dados["formato"], "pedido")
        self.assertEqual(dados["empresa"], "EMPRESA COMPRADORA LTDA")
        self.assertEqual((cont["novos"], cont["ignorados"]), (3, 2))
        self.assertEqual(ProjetoOmie.objects.get(nome="T1_Obra_Teste").contrato, self.contrato)
        self.assertIsNone(ProjetoOmie.objects.get(nome="Projeto_Desconhecido").contrato)  # "não importar" salvo
        p = PedidoCompra.objects.get(numero="101")
        self.assertEqual(p.valor, D("1000.00"))
        self.assertEqual(p.previsao_entrega, date(2026, 11, 20))
        self.assertEqual([(i.sintetico, i.valor, i.categoria) for i in p.itens.all()], [(True, D("1000.00"), "")])
        _, cont = self._importar(pedidos_ficticios())
        self.assertEqual(cont["iguais"], 3)
        self.assertEqual(PedidoCompra.objects.count(), 3)
        _, cont = self._importar(pedidos_ficticios(valor_101=1200))
        self.assertEqual(cont["atualizados"], 1)
        self.assertEqual(PedidoCompra.objects.get(numero="101").itens.get().valor, D("1200.00"))
        self.assertEqual(ImportacaoOmie.objects.count(), 3)

    def test_tabela_dinamica_sem_situacao_e_classificacao_automatica(self):
        dados = importacao.ler_pedidos(pivot_ficticio())
        self.assertEqual(dados["formato"], "item")
        self.assertFalse(dados["tem_situacao"])
        self.assertTrue(any("Situação da Aprovação" in a for a in dados["avisos"]))
        por = {p["numero"]: p for p in dados["pedidos"]}
        self.assertEqual(set(por), {"201", "202", "203", "204", "205"})
        self.assertEqual(len(por["201"]["itens"]), 2)  # 2ª linha sem número herda o pedido 201
        self.assertEqual(por["202"]["fornecedor"], "EPI FICTÍCIO")
        self.assertEqual(por["204"]["fornecedor"], "SERVIÇOS FICTÍCIOS")  # fornecedor herdado da linha de cima
        self.assertEqual(por["201"]["valor"], "4220.00")  # valor total da compra (com IPI)
        self.assertEqual(por["205"]["projeto"], "")  # N/D = sem projeto
        self.assertEqual(por["201"]["previsao_entrega"], "2026-11-10")
        _, cont = self._importar(pivot_ficticio(), {"T1_Obra_Teste": self.contrato, "T1_Montagem_Obra": self.contrato,
                                                    "Fábrica": None})
        self.assertEqual((cont["novos"], cont["ignorados"]), (3, 2))
        itens = {i.descricao: i for i in ItemPedido.objects.all()}
        self.assertEqual((itens["CHAPA 1/4POL ASTM A36"].categoria, itens["CHAPA 1/4POL ASTM A36"].grupo,
                          itens["CHAPA 1/4POL ASTM A36"].origem_classificacao), ("aco", "Chapas", "regra"))
        self.assertEqual(itens["PARAFUSO SEXTAVADO M12"].grupo, "Fixadores")
        self.assertEqual(itens["LUVA VAQUETA"].categoria, "montagem_despesas")  # projeto de montagem
        self.assertEqual((itens["OUTROS SERVICOS DE TERCEIROS"].categoria,
                          itens["OUTROS SERVICOS DE TERCEIROS"].grupo), ("", "Serviços de terceiros"))
        self.assertEqual(PedidoCompra.objects.get(numero="201").situacao_aprovacao, "")
        # dois projetos no mesmo contrato e "Fábrica" lembrada como não importar
        self.assertEqual(set(self.contrato.projetos_omie.values_list("nome", flat=True)),
                         {"T1_Obra_Teste", "T1_Montagem_Obra"})
        vinc = importacao.vinculos_projetos(self.org, ["Fábrica", "T1_Obra_Teste"], [self.contrato])
        self.assertEqual(vinc["Fábrica"], (None, "salvo"))
        self.assertEqual(vinc["T1_Obra_Teste"], (self.contrato, "salvo"))

    def test_correcao_manual_prevalece_e_ensina_o_mesmo_produto(self):
        self._importar(pivot_ficticio(), {"T1_Obra_Teste": self.contrato, "T1_Montagem_Obra": self.contrato})
        servico = ItemPedido.objects.get(descricao="OUTROS SERVICOS DE TERCEIROS")
        luva = ItemPedido.objects.get(descricao="LUVA VAQUETA")
        importacao.classificar(servico, "engenharia", self.gestor)
        importacao.classificar(luva, "outros", self.gestor)
        # reimportar com mudança no pedido 202 não desfaz a correção manual
        _, cont = self._importar(pivot_ficticio(qtd_luva=12))
        self.assertEqual(cont["atualizados"], 1)
        luva = ItemPedido.objects.get(descricao="LUVA VAQUETA")
        self.assertEqual((luva.categoria, luva.origem_classificacao, luva.quantidade), ("outros", "manual", D("12")))
        self.assertEqual(ItemPedido.objects.get(descricao="OUTROS SERVICOS DE TERCEIROS").categoria, "engenharia")
        self.assertTrue(SugestaoCategoria.objects.filter(tipo="produto", chave="1-SV", categoria="engenharia").exists())
        # mesmo produto em outro pedido: aprendido
        extra = list(pivot_ficticio().getvalue() and [])
        dados = importacao.ler_pedidos(xlsx([["Pedidos"], CAB_PIVOT,
            ["15/11/2026", "OUTRO", "206", "1-SV - OUTROS SERVICOS DE TERCEIROS", "UN", "55.555.555/0001-55",
             "OUTROS SERVICOS DE TERCEIROS", "1-SV", "T1_Obra_Teste", "", "04/11/2026", 1, 500, 0, 500, 500, 1]]))
        importacao.gravar_pedidos(self.org, dados, "EMPRESA COMPRADORA LTDA", {"T1_Obra_Teste": self.contrato})
        novo = ItemPedido.objects.get(pedido__numero="206")
        self.assertEqual((novo.categoria, novo.origem_classificacao), ("engenharia", "aprendida"))

    def test_relatorio_por_item_substitui_item_unico_e_mantem_categoria_do_pedido(self):
        self._importar(pedidos_ficticios())
        importacao.classificar(ItemPedido.objects.get(pedido__numero="101"), "componentes", self.gestor)
        dados, cont = self._importar(itens_ficticios())
        self.assertEqual(dados["formato"], "item")
        self.assertTrue(any("linha(s) de total" in a for a in dados["avisos"]))
        p = PedidoCompra.objects.get(numero="101")
        itens = list(p.itens.all())
        # chapa: a regra reconhece (aço); parafuso também (componentes, fixadores)
        self.assertEqual([(i.descricao, i.valor, i.categoria, i.grupo) for i in itens],
                         [("CHAPA ASTM A36 6,35MM", D("760.00"), "aco", "Chapas"),
                          ("PARAFUSO M16", D("240.00"), "componentes", "Fixadores")])
        self.assertEqual(itens[1].quantidade_recebida, D("100"))
        self.assertEqual(p.valor, D("1000.00"))
        self._importar(pedidos_ficticios())  # a exportação por pedido depois não apaga os itens reais
        self.assertEqual(p.itens.count(), 2)

    def test_fornecedor_aprendido_vale_quando_nenhuma_regra_reconhece(self):
        self._importar(pedidos_ficticios())
        importacao.classificar(ItemPedido.objects.get(pedido__numero="101"), "aco", self.gestor)
        extra = [["Aguardando entrega", "Aprovado", 106.0, "AÇOS FICTÍCIOS", 300, "", None, "", "", "T1_Obra_Teste",
                  "Aços Fictícios Ltda", "11.111.111/0001-11", None, None]]
        self._importar(pedidos_ficticios(extra=extra))
        novo = ItemPedido.objects.get(pedido__numero="106")
        self.assertEqual((novo.categoria, novo.origem_classificacao), ("aco", "fornecedor"))

    def test_arquivo_sem_projeto_e_erro(self):
        dados = importacao.ler_pedidos(xlsx([["Número", "Valor Total do Pedido", "Situação", "Fornecedor (Nome Fantasia)",
                                              "Situação da Aprovação"], [1, 10, "x", "y", "Aprovado"]]))
        self.assertTrue(any("Projeto" in e for e in dados["erros"]))

    def test_sugestao_de_contrato_pelos_digitos_do_codigo(self):
        self.contrato.codigo = "J012345"
        self.contrato.save()
        vinc = importacao.vinculos_projetos(self.org, ["JP012345_Montagem_X", "ZZ999_Y"], [self.contrato, self.outro])
        self.assertEqual(vinc["JP012345_Montagem_X"], (self.contrato, "codigo"))
        self.assertEqual(vinc["ZZ999_Y"], (None, ""))


class ResumoCompras(TestCase):
    def setUp(self):
        montar(self)
        self.contrato.codigo = "T1"
        self.contrato.save()
        importacao.gravar_budget(self.contrato, importacao.ler_budget(budget_ficticio()), "soma das linhas", self.gestor)
        dados = importacao.ler_pedidos(pedidos_ficticios())
        importacao.gravar_pedidos(self.org, dados, dados["empresa"], {"T1_Obra_Teste": self.contrato}, self.gestor)

    def test_pedido_fora_do_ultimo_arquivo_e_grupos(self):
        dados = importacao.ler_pedidos(pedidos_ficticios())
        sem_101 = dict(dados, pedidos=[p for p in dados["pedidos"] if p["numero"] != "101"])
        importacao.gravar_pedidos(self.org, sem_101, dados["empresa"], {"T1_Obra_Teste": self.contrato})
        r = resumo(self.contrato, hoje=date(2026, 11, 1))
        fora = next(a for a in r.alertas if "último arquivo" in a["texto"])
        self.assertEqual(fora["pedidos"], "101")
        self.assertEqual(r.ultima["dias"], 0)
        nomes = [n for n, _ in r.comprado_por_grupo]
        self.assertEqual(nomes[-1], "A classificar")

    def test_budget_comprado_em_aprovacao_e_alertas(self):
        importacao.classificar(ItemPedido.objects.get(pedido__numero="101"), "aco", self.gestor)
        r = resumo(self.contrato, hoje=date(2026, 12, 3))
        por = {l.categoria: l for l in r.linhas}
        self.assertEqual(por["aco"].orcado, D("1500.00"))
        self.assertEqual(por["aco"].comprado, D("1000.00"))
        self.assertEqual(por["aco"].saldo, D("500.00"))
        self.assertEqual(por[None].em_aprovacao, D("500.00"))  # 102 sem aprovação e sem categoria
        self.assertEqual(r.total.comprometido, D("1500.00"))  # 103 cancelado não conta
        self.assertEqual(r.a_classificar, 1)
        textos = " | ".join(a["texto"] for a in r.alertas)
        self.assertIn("Entrega atrasada", textos)  # 101 previsto para 20/11
        self.assertIn("sem aprovação", textos)
        self.assertIn("a classificar", textos)

    def test_acima_e_fora_do_budget(self):
        importacao.classificar(ItemPedido.objects.get(pedido__numero="101"), "frete", self.gestor)
        importacao.classificar(ItemPedido.objects.get(pedido__numero="102"), "retrabalho", self.gestor)
        r = resumo(self.contrato, hoje=date(2026, 11, 1))
        por = {l.categoria: l for l in r.linhas}
        self.assertTrue(por["frete"].acima_do_budget)
        self.assertTrue(por["retrabalho"].fora_do_budget)
        textos = " | ".join(a["texto"] for a in r.alertas)
        self.assertIn("acima do budget", textos)
        self.assertIn("sem budget", textos)


class TelasEPermissoes(TestCase):
    def setUp(self):
        montar(self)
        self.contrato.codigo = "T1"
        self.contrato.save()
        self.suprimentos = usuario(self.org, "suprimentos", ["suprimentos"])
        ContratoMembro.objects.create(contrato=self.contrato, usuario=self.suprimentos)

    def _upload(self, buf, nome):
        return SimpleUploadedFile(nome, buf.getvalue(),
                                  content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    def test_fluxo_completo_pela_tela(self):
        self.client.force_login(self.suprimentos)
        r = self.client.post(f"/compras/contrato/{self.contrato.pk}/importar-budget/",
                             {"arquivo": self._upload(budget_ficticio(), "budget.xlsx")})
        self.assertRedirects(r, f"/compras/contrato/{self.contrato.pk}/importar-budget/previa/")
        r = self.client.get(r.url)
        self.assertContains(r, "10.600,01")
        r = self.client.post(f"/compras/contrato/{self.contrato.pk}/importar-budget/previa/",
                             {"acao": "confirmar", "justificativa": "Vale a soma das linhas", "cat_0": "aco"})
        self.assertEqual(r.status_code, 302)
        r = self.client.post("/compras/importar-pedidos/", {"arquivo": self._upload(pedidos_ficticios(), "pc.xlsx")})
        self.assertRedirects(r, "/compras/importar-pedidos/previa/")
        r = self.client.get("/compras/importar-pedidos/previa/")
        self.assertContains(r, "T1_Obra_Teste")
        self.assertContains(r, "sugerido pelo código do contrato")
        r = self.client.post("/compras/importar-pedidos/previa/",
                             {"empresa": "Empresa Compradora Ltda", "proj_0": str(self.contrato.pk), "proj_1": ""})
        self.assertEqual(ImportacaoOmie.objects.get().usuario, self.suprimentos)
        self.assertRedirects(r, "/compras/itens/")
        self.assertEqual(PedidoCompra.objects.filter(empresa="EMPRESA COMPRADORA LTDA").count(), 3)
        item = ItemPedido.objects.get(pedido__numero="101")
        r = self.client.post("/compras/itens/", {f"cat_{item.pk}": "aco"})
        item.refresh_from_db()
        self.assertEqual(item.categoria, "aco")
        self.assertEqual(item.origem_classificacao, "manual")
        r = self.client.get("/compras/itens/?filtro=todos")
        self.assertContains(r, "atualizados <b>hoje")
        r = self.client.get(f"/contratos/{self.contrato.pk}/?aba=custos")
        self.assertContains(r, "Compras × budget")
        self.assertContains(r, "O que foi comprado")
        self.assertContains(r, "Aço (matéria-prima)")
        self.assertNotContains(r, "Margem orçada")  # suprimentos não vê margem

    def test_perfis_sem_acesso(self):
        self.client.force_login(self.financeiro)  # membro do contrato, mas fora de compras
        self.assertEqual(self.client.get("/compras/itens/").status_code, 403)
        self.assertEqual(self.client.get("/compras/importar-pedidos/").status_code, 403)
        self.assertEqual(self.client.get(f"/compras/contrato/{self.contrato.pk}/importar-budget/").status_code, 403)
        r = self.client.get(f"/contratos/{self.contrato.pk}/?aba=custos")
        self.assertContains(r, "não acessa os custos")
        self.client.force_login(self.intruso)  # gestor de outro contrato
        self.assertEqual(self.client.get(f"/compras/contrato/{self.contrato.pk}/importar-budget/").status_code, 404)

    def test_nao_classifica_item_de_contrato_alheio(self):
        dados = importacao.ler_pedidos(pedidos_ficticios())
        importacao.gravar_pedidos(self.org, dados, dados["empresa"], {"T1_Obra_Teste": self.contrato})
        item = ItemPedido.objects.get(pedido__numero="101")
        self.client.force_login(self.intruso)
        self.client.post("/compras/itens/", {f"cat_{item.pk}": "aco"})
        item.refresh_from_db()
        self.assertEqual(item.categoria, "")
