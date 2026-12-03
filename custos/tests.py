"""Gestão de Compras e Gestão de Custos (Fase 1). Planilhas fictícias no mesmo layout dos arquivos reais.

Os testes de aceitação da especificação da Fase 1 estão em AceiteFase1 (nomes começam com o número do item)."""
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from openpyxl import Workbook

from core.testes_base import montar, usuario
from openpyxl import load_workbook

from contratos.models import Cliente, Contrato, ContratoMembro, Segmento
from custos import importacao, painel
from custos.models import EmpresaCompradora, ImportacaoOmie, ItemPedido, PedidoCompra, ProjetoOmie, SugestaoCategoria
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


def cadastrar_empresas(org):
    EmpresaCompradora.objects.create(organizacao=org, nome="EMPRESA COMPRADORA")


class ImportacaoPedidos(TestCase):
    def setUp(self):
        montar(self)
        self.contrato.codigo = "T1"
        self.contrato.save()
        cadastrar_empresas(self.org)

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
        self.assertEqual(set(PedidoCompra.objects.values_list("empresa", flat=True)), {"EMPRESA COMPRADORA"})

    def test_empresa_compradora_precisa_estar_cadastrada_e_nome_e_padronizado(self):
        dados = importacao.ler_pedidos(pedidos_ficticios())
        with self.assertRaises(RegraViolada):
            importacao.gravar_pedidos(self.org, dados, "Outra Empresa S.A.", {"T1_Obra_Teste": self.contrato})
        self.assertFalse(PedidoCompra.objects.exists())
        self.assertEqual(importacao.empresa_canonica("Empresa Compradora Ltda."), "EMPRESA COMPRADORA")
        self.assertEqual(importacao.empresa_padrao(self.org, "EMPRESA COMPRADORA LTDA"), "EMPRESA COMPRADORA")
        nova = importacao.cadastrar_empresa(self.org, "Fábrica Fictícia Ltda.", "direto")
        self.assertEqual((nova.nome, nova.tipo), ("FABRICA FICTICIA", "direto"))
        cont = importacao.gravar_pedidos(self.org, dados, nova, {"T1_Obra_Teste": self.contrato})
        self.assertEqual(cont["importacao"].empresa, "FABRICA FICTICIA")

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


def arquivo_itens(linhas, empresa="EMPRESA COMPRADORA LTDA"):
    """Relatório por item com Situação e Situação da Aprovação. linhas: dicts com pedido, projeto, descricao, valor."""
    rows = [[f"{empresa} - Pedidos de Compra e Importação de Mercadorias - Por Previsão de Entrega"], CAB_ITEM]
    for l in linhas:
        rows.append(["Compra", l.get("situacao", "Aguardando entrega"), l.get("aprovacao", "Aprovado"),
                     l.get("previsao", datetime(2027, 1, 10)), l.get("fornecedor", "FORNECEDOR FICTÍCIO"),
                     l["pedido"], l["descricao"], "PC", 1, 0, l["valor"], l["valor"], l["projeto"],
                     l.get("codigo", ""), "11.111.111/0001-11"])
    return xlsx(rows)


CENARIO = [  # T1 tem budget (budget_ficticio); T-2 não tem
    {"pedido": "301", "projeto": "T1_Obra_Teste", "descricao": "CHAPA ASTM A36 6,35MM", "valor": 1200, "codigo": "CH"},
    {"pedido": "302", "projeto": "T1_Obra_Teste", "descricao": "MOTORREDUTOR 5CV", "valor": 2500, "codigo": "MR"},
    {"pedido": "303", "projeto": "T1_Obra_Teste", "descricao": "CORREIA TRANSPORTADORA 24POL", "valor": 800,
     "aprovacao": "Aguardando Aprovação", "codigo": "CR"},
    {"pedido": "304", "projeto": "T1_Obra_Teste", "descricao": "LUVA VAQUETA", "valor": 150, "codigo": "LV"},
    {"pedido": "305", "projeto": "T1_Obra_Teste", "descricao": "TINTA EPOXI", "valor": 9999, "situacao": "Cancelado"},
    {"pedido": "306", "projeto": "T1_Obra_Teste", "descricao": "SERVICO DE RETRABALHO", "valor": 100, "codigo": "SV"},
    {"pedido": "401", "projeto": "T2_Obra_Teste", "descricao": "CHAPA ASTM A36 6,35MM", "valor": 700, "codigo": "CH"},
]


class Cenario(TestCase):
    """Dois contratos do mesmo cliente: T1 com budget e T-2 sem budget, em segmentos diferentes."""

    def setUp(self):
        montar(self)
        self.contrato.codigo = "T1"
        self.contrato.save()
        cadastrar_empresas(self.org)
        self.fert = Segmento.objects.create(organizacao=self.org, nome="Fertilizantes")
        self.mine = Segmento.objects.create(organizacao=self.org, nome="Mineração")
        cliente = self.contrato.cliente
        cliente.segmento = self.fert
        cliente.save()
        self.outro.segmento = self.mine  # segmento do contrato prevalece sobre o do cliente
        self.outro.save()
        self.suprimentos = usuario(self.org, "suprimentos", ["suprimentos"])
        self.comercial = usuario(self.org, "comercial", ["comercial"])
        for u in (self.suprimentos, self.comercial):
            ContratoMembro.objects.create(contrato=self.contrato, usuario=u)
        importacao.gravar_budget(self.contrato, importacao.ler_budget(budget_ficticio()), "soma das linhas",
                                 self.comercial)
        self.mapa = {"T1_Obra_Teste": self.contrato, "T2_Obra_Teste": self.outro}
        self.cont = self.importar(CENARIO)

    def importar(self, linhas, mapa=None):
        dados = importacao.ler_pedidos(arquivo_itens(linhas))
        self.assertEqual(dados["erros"], [])
        return importacao.gravar_pedidos(self.org, dados, "EMPRESA COMPRADORA", mapa or self.mapa, self.suprimentos,
                                         "dia.xlsx")

    def ui(self, filtros=None, **kw):
        return painel.custos_ui(Contrato.objects.all(), filtros, hoje=date(2026, 12, 3), **kw)

    def cat(self, ui, categoria):
        return next(cn for cn in ui["categorias"] if cn.categoria == categoria)


class AceiteFase1(Cenario):
    def test_01_importacao_unica_alimenta_varios_contratos(self):
        self.assertEqual((self.cont["novos"], self.cont["ignorados"]), (7, 0))
        self.assertEqual(ImportacaoOmie.objects.count(), 1)
        self.assertEqual(set(self.contrato.pedidos_compra.values_list("numero", flat=True)),
                         {"301", "302", "303", "304", "305", "306"})
        self.assertEqual(list(self.outro.pedidos_compra.values_list("numero", flat=True)), ["401"])

    def test_02_reimportar_nao_duplica(self):
        cont = self.importar(CENARIO)
        self.assertEqual((cont["novos"], cont["atualizados"], cont["iguais"]), (0, 0, 7))
        self.assertEqual(PedidoCompra.objects.count(), 7)
        self.assertEqual(ItemPedido.objects.count(), 7)

    def test_03_atualizacao_de_pedido(self):
        linhas = [dict(l, valor=1300) if l["pedido"] == "301" else l for l in CENARIO]
        cont = self.importar(linhas)
        self.assertEqual(cont["atualizados"], 1)
        self.assertEqual(PedidoCompra.objects.get(numero="301").valor, D("1300.00"))
        self.assertEqual(self.cat(self.ui(), "aco").valores.comprado_previsto, D("1300.00"))

    def test_04_cancelado_nao_conta(self):
        ui = self.ui()
        self.assertEqual(ui["indicadores"]["cancelados"], 1)
        self.assertEqual(ui["indicadores"]["pedidos"], 6)
        self.assertEqual(self.cat(ui, "pintura").valores.comprometido, D("0"))  # tinta 9999 cancelada
        self.assertEqual(ui["total"].comprometido, D("5450.00"))

    def test_05_ausente_no_arquivo_nao_e_cancelado(self):
        self.importar([l for l in CENARIO if l["pedido"] != "302"])
        r = resumo(self.contrato, hoje=date(2026, 12, 3))
        p302 = next(x for x in r["pedidos"] if x["p"].numero == "302")
        self.assertTrue(p302["ausente"] and p302["conta"])
        self.assertEqual(self.cat(r["ui"], "componentes").valores.comprado, D("2500.00"))  # continua contando
        self.assertTrue(any("ausentes no último arquivo" in a["texto"] and a["pedidos"] == "302" for a in r["alertas"]))
        self.assertFalse(next(x for x in r["pedidos"] if x["p"].numero == "305")["ausente"])  # cancelado não alerta

    def test_06_budget_importado_por_contrato(self):
        orc = self.contrato.orcamentos_compras.get()
        self.assertEqual((orc.numero, orc.total_linhas, orc.criado_por), (1, D("10600.01"), self.comercial))
        self.assertEqual(orc.linhas.get(codigo="1.1.1").grupo, "Motores e redutores")
        self.assertEqual(orc.linhas.get(codigo="1.1", categoria="aco").equipamento, "EQUIPAMENTO 1 – TRANSPORTE")

    def test_07_budget_original_preservado_apos_revisao(self):
        previa = importacao.ler_budget(budget_ficticio())
        for l in previa["linhas"]:
            if l["codigo"] == "1.1" and l["categoria"] == "aco":
                l["valor"] = "2000.00"
        importacao.gravar_budget(self.contrato, previa, "Aumento de escopo", self.comercial)
        aco = self.cat(self.ui(), "aco").valores
        self.assertEqual((aco.orcado, aco.orcado_original, aco.variacao_budget),
                         (D("2500.00"), D("1500.00"), D("1000.00")))
        self.assertEqual(self.contrato.orcamentos_compras.get(numero=1).linhas.get(codigo="1.1", categoria="aco").valor,
                         D("1000.00"))
        ui = self.ui(base="original")
        self.assertEqual(next(b for b in ui["barras"] if b["rotulo"] == "Aço (matéria-prima)")["base"], D("1500.00"))

    def test_08_comparacao_por_categoria(self):
        aco = self.cat(self.ui(), "aco").valores
        self.assertEqual((aco.orcado, aco.comprado_previsto, aco.sem_budget), (D("1500.00"), D("1200.00"), D("700.00")))
        self.assertEqual(aco.pct_comprometido, D("80.00"))  # T-2 (sem budget) fica fora do percentual
        self.assertEqual(aco.saldo_com_pendencias, D("300.00"))
        self.assertEqual(aco.faixa[0], "atencao")

    def test_09_comparacao_por_grupo_so_onde_o_budget_detalha(self):
        ui = self.ui()
        comp = self.cat(ui, "componentes")
        self.assertTrue(comp.grupo_comparavel)
        motores = comp.grupos["Motores e redutores"].valores
        self.assertEqual((motores.orcado, motores.comprado, motores.faixa[0]), (D("2000.00"), D("2500.00"), "desvio"))
        correias = comp.grupos["Correias, polias e transmissão"].valores
        self.assertEqual((correias.em_aprovacao, correias.pct_comprometido), (D("800.00"), D("80.00")))
        aco = self.cat(ui, "aco")
        self.assertFalse(aco.grupo_comparavel)  # budget de aço por equipamento, sem grupo
        self.assertEqual(aco.grupos["Chapas"].valores.faixa[0], "nao_comparavel")
        self.assertIsNone(aco.grupos["Chapas"].valores.saldo_com_pendencias)

    def test_10_acima_do_budget_e_nao_previsto(self):
        ui = self.ui()
        comp = self.cat(ui, "componentes").valores
        self.assertTrue(comp.acima_do_budget)
        self.assertEqual((comp.comprometido, comp.desvio, comp.pct_comprometido), (D("3300.00"), D("299.99"),
                                                                                    D("110.00")))
        fab = self.cat(ui, "fabricacao").valores  # luva: T1 tem budget, mas não nesta categoria
        self.assertEqual((fab.orcado, fab.nao_previsto, fab.faixa[0]), (D("0"), D("150.00"), "sem_referencia"))
        ind = ui["indicadores"]
        self.assertEqual([cn.categoria for cn in ind["categorias_acima"]], ["componentes"])
        self.assertEqual([(c.codigo, v) for c, v in ind["nao_previstas"]], [("T1", D("150.00"))])  # sem o a classificar
        self.assertEqual([c.codigo for c in ind["contratos_sem_budget"]], ["T-2"])
        self.assertEqual((ind["itens_a_classificar"], ind["valor_a_classificar"]), (1, D("100.00")))

    def test_11_aprovado_e_em_aprovacao(self):
        t = self.ui()["total"]
        self.assertEqual((t.comprado, t.em_aprovacao, t.comprometido), (D("4650.00"), D("800.00"), D("5450.00")))
        self.assertEqual(t.comprometido_previsto, D("4500.00"))
        self.assertEqual(t.saldo_apos_aprovados, D("6900.01"))  # 10600,01 − 3700 previstos aprovados
        self.assertEqual(t.saldo_com_pendencias, D("6100.01"))
        so_aprovado = self.ui(medida="comprado")
        comp = next(b for b in so_aprovado["barras"] if b["rotulo"] == "Componentes (itens comerciais)")
        self.assertEqual(comp["medida"], D("2500.00"))

    def test_12_consolidacao_soma_os_contratos_sem_misturar_referencia(self):
        ui, t1 = self.ui(), self.ui({"contratos": [str(self.contrato.pk)]})
        t2 = self.ui({"contratos": [str(self.outro.pk)]})
        self.assertEqual(ui["total"].comprometido, t1["total"].comprometido + t2["total"].comprometido)
        self.assertEqual(ui["total"].saldo_com_pendencias, t1["total"].saldo_com_pendencias)  # T-2 não reduz saldo
        self.assertFalse(t2["total"].tem_referencia)
        self.assertEqual(t2["total"].faixa[0], "sem_referencia")
        self.assertEqual(sum((cn.valores.comprometido for cn in ui["categorias"]), D("0")), ui["total"].comprometido)
        for cn in ui["categorias"]:  # níveis conciliam
            self.assertEqual(sum((g.valores.comprometido for g in cn.grupos.values()), D("0")), cn.valores.comprometido)

    def test_13_filtros_por_segmento_cliente_contrato_e_categoria(self):
        self.assertEqual([c.codigo for c in self.ui({"segmentos": [str(self.fert.pk)]})["contratos"]], ["T1"])
        self.assertEqual([c.codigo for c in self.ui({"segmentos": [str(self.mine.pk)]})["contratos"]], ["T-2"])
        sem = Cliente.objects.create(organizacao=self.org, razao_social="Cliente sem segmento")
        Contrato.objects.create(organizacao=self.org, cliente=sem, codigo="T3", titulo="Sem segmento",
                                valor_bruto=D("1"), status=Contrato.Status.VIGENTE)
        self.assertEqual([c.codigo for c in self.ui({"segmentos": ["sem"]})["contratos"]], ["T3"])
        self.assertEqual(len(self.ui({"clientes": [str(sem.pk)]})["contratos"]), 1)
        so_aco = self.ui({"categorias": ["aco"]})
        self.assertEqual([cn.categoria for cn in so_aco["categorias"]], ["aco"])
        self.assertEqual(so_aco["total"].comprometido, D("1900.00"))
        por_seg = {v.rotulo: v for v in self.ui(perspectiva="segmento")["perspectivas"]}
        self.assertEqual(por_seg["Mineração"].sem_budget, D("700.00"))
        self.assertEqual(por_seg["Fertilizantes"].orcado, D("10600.01"))
        por_emp = self.ui(perspectiva="empresa")["perspectivas"]
        self.assertEqual([(v.rotulo, v.comprometido, v.comparavel) for v in por_emp],
                         [("EMPRESA COMPRADORA", D("5450.00"), False)])

    def test_14_painel_e_aba_do_contrato_mostram_os_mesmos_numeros(self):
        aba = painel.serializar(resumo(self.contrato, hoje=date(2026, 12, 3))["ui"])
        filtrado = painel.serializar(self.ui({"contratos": [str(self.contrato.pk)]}))
        for chave in ("total", "categorias", "barras", "indicadores"):
            self.assertEqual(aba[chave], filtrado[chave], chave)
        self.client.force_login(self.diretoria)
        js = self.client.get(f"/custos/?contrato={self.contrato.pk}&formato=json").json()
        self.assertEqual(js["total"]["comprometido"], "4750.00")
        r = self.client.get(f"/contratos/{self.contrato.pk}/?aba=custos")
        self.assertContains(r, "4.750,00")

    def test_15_permissoes_por_perfil(self):
        url_budget = f"/compras/budgets/{self.contrato.pk}/importar/"
        arquivo = SimpleUploadedFile("dia.xlsx", arquivo_itens(CENARIO).getvalue())
        item = ItemPedido.objects.get(pedido__numero="306")
        # Suprimentos: importa e classifica, não importa budget
        self.client.force_login(self.suprimentos)
        self.assertEqual(self.client.get("/compras/importacoes/").status_code, 200)
        self.assertEqual(self.client.get(url_budget).status_code, 403)
        self.assertEqual(self.client.get("/custos/").status_code, 200)
        # Comercial: importa budget e consulta; não importa pedidos nem classifica
        self.client.force_login(self.comercial)
        self.assertEqual(self.client.get(url_budget).status_code, 200)
        self.assertEqual(self.client.post("/compras/importacoes/", {"arquivo": arquivo}).status_code, 403)
        self.assertEqual(self.client.post("/compras/itens/", {f"cat_{item.pk}": "engenharia"}).status_code, 403)
        self.assertEqual(self.client.get("/custos/").status_code, 200)
        # Financeiro (controladoria): só consulta
        self.client.force_login(self.financeiro)
        self.assertEqual(self.client.get("/custos/").status_code, 200)
        self.assertEqual(self.client.get("/compras/itens/").status_code, 200)
        self.assertEqual(self.client.get(url_budget).status_code, 403)
        self.assertEqual(self.client.post("/compras/projetos/", {}).status_code, 403)
        item.refresh_from_db()
        self.assertEqual(item.categoria, "")
        # Obra e PCP: sem acesso
        for u in (self.obra, self.pcp):
            self.client.force_login(u)
            self.assertEqual(self.client.get("/custos/").status_code, 403)
            self.assertEqual(self.client.get("/compras/importacoes/").status_code, 403)
            self.assertContains(self.client.get(f"/contratos/{self.contrato.pk}/?aba=custos"), "não acessa os custos")

    def test_16_sem_acesso_a_contrato_alheio(self):
        self.client.force_login(self.intruso)  # gestor só do T-2
        js = self.client.get("/custos/?formato=json").json()
        self.assertEqual([c["codigo"] for c in js["contratos"]], ["T-2"])
        self.assertEqual(js["total"]["comprometido"], "700.00")
        self.assertEqual(self.client.get(f"/custos/?contrato={self.contrato.pk}&formato=json").json()["contratos"], [])
        self.assertNotContains(self.client.get("/compras/budgets/"), ">T1<")
        self.assertEqual(self.client.get(f"/compras/budgets/{self.contrato.pk}/importar/").status_code, 404)
        r = self.client.get("/compras/itens/?filtro=todos")
        self.assertNotContains(r, "MOTORREDUTOR")
        self.assertContains(r, "CHAPA ASTM A36")
        r = self.client.get("/compras/projetos/")
        self.assertContains(r, "(sem acesso)")
        self.assertNotContains(r, "13.749,00")  # valor dos pedidos do T1 fica oculto
        item = ItemPedido.objects.get(pedido__numero="306")
        self.client.post("/compras/itens/", {f"cat_{item.pk}": "engenharia"})
        item.refresh_from_db()
        self.assertEqual(item.categoria, "")

    def test_17_classificacao_manual_preservada(self):
        item = ItemPedido.objects.get(pedido__numero="304")
        importacao.classificar(item, "montagem_despesas", self.suprimentos)
        self.importar([dict(l, valor=160) if l["pedido"] == "304" else l for l in CENARIO])
        item = ItemPedido.objects.get(pedido__numero="304")
        self.assertEqual((item.categoria, item.origem_classificacao, item.valor), ("montagem_despesas", "manual",
                                                                                  D("160.00")))
        self.assertEqual(self.cat(self.ui(), "montagem_despesas").valores.comprometido_previsto, D("160.00"))

    def test_18_sem_margem_nem_custo_total_no_json_e_na_aba(self):
        self.client.force_login(self.suprimentos)
        corpo = self.client.get("/custos/?formato=json").content.decode()
        for proibido in ("margem", "custo_orcado", "valor_bruto", "receita"):
            self.assertNotIn(proibido, corpo)
        r = self.client.get(f"/contratos/{self.contrato.pk}/?aba=custos")
        self.assertNotContains(r, "Margem orçada")

    def test_19_resultado_da_importacao(self):
        imp = self.cont["importacao"]
        self.assertEqual((imp.pedidos, imp.novos, imp.projetos_novos, imp.projetos_sem_vinculo, imp.itens_pendentes),
                         (7, 7, 2, 0, 1))
        self.assertEqual(imp.itens_classificados, 6)
        self.client.force_login(self.suprimentos)
        r = self.client.get(f"/compras/importacoes/{imp.pk}/")
        self.assertContains(r, "Resultado da importação")
        self.assertContains(r, "EMPRESA COMPRADORA")
        self.client.force_login(self.intruso)
        self.assertEqual(self.client.get(f"/compras/importacoes/{imp.pk + 99}/").status_code, 404)

    def test_20_exportacao_excel_com_os_mesmos_numeros(self):
        self.client.force_login(self.diretoria)
        r = self.client.get("/custos/?formato=xlsx")
        self.assertEqual(r["Content-Type"], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        ws = load_workbook(BytesIO(r.content)).active
        total = next(row for row in ws.iter_rows(values_only=True) if row[0] == "Total")
        self.assertEqual(D(str(total[8])), D("5450.00"))  # comprometido

    def test_21_filtros_ficam_guardados_e_limpar(self):
        self.client.force_login(self.diretoria)
        self.assertEqual(self.client.get(f"/custos/?segmento={self.mine.pk}").status_code, 200)
        r = self.client.get("/custos/")
        self.assertRedirects(r, f"/custos/?segmento={self.mine.pk}")
        r = self.client.get("/custos/?limpar=1")
        self.assertRedirects(r, "/custos/")
        self.assertEqual(self.client.get("/custos/").status_code, 200)

    def test_22_projeto_religado_leva_pedidos_e_nao_desliga_com_pedidos(self):
        proj = ProjetoOmie.objects.get(nome="T2_Obra_Teste")
        self.client.force_login(self.diretoria)
        self.client.post("/compras/projetos/", {f"proj_{proj.pk}": ""})
        self.assertEqual(ProjetoOmie.objects.get(pk=proj.pk).contrato, self.outro)  # bloqueado: há pedidos
        self.client.post("/compras/projetos/", {f"proj_{proj.pk}": str(self.contrato.pk)})
        self.assertEqual(PedidoCompra.objects.get(numero="401").contrato, self.contrato)


class TelasFase1(Cenario):
    def _upload(self, buf, nome):
        return SimpleUploadedFile(nome, buf.getvalue(),
                                  content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    def test_fluxo_completo_pela_tela(self):
        # Comercial importa a revisão do budget pela carteira de budgets
        self.client.force_login(self.comercial)
        url = f"/compras/budgets/{self.contrato.pk}/importar/"
        r = self.client.post(url, {"arquivo": self._upload(budget_ficticio(), "budget.xlsx")})
        self.assertRedirects(r, url + "previa/")
        self.assertContains(self.client.get(r.url), "10.600,01")
        r = self.client.post(url + "previa/", {"acao": "confirmar", "justificativa": "Revisão de teste", "cat_0": "aco"})
        self.assertRedirects(r, "/compras/budgets/")
        self.assertContains(self.client.get("/compras/budgets/"), "Revisado (rev. 2)")
        # Suprimentos importa o arquivo do dia e cadastra uma empresa de faturamento direto
        self.client.force_login(self.suprimentos)
        arq = arquivo_itens([{"pedido": "501", "projeto": "T1_Obra_Teste", "descricao": "PARAFUSO M16", "valor": 90}],
                            empresa="Fábrica Fictícia Ltda.")
        r = self.client.post("/compras/importacoes/", {"arquivo": self._upload(arq, "fd.xlsx")})
        self.assertRedirects(r, "/compras/importacoes/previa/")
        r = self.client.get(r.url)
        self.assertContains(r, "FABRICA FICTICIA")  # lido do título, ainda não cadastrado
        r = self.client.post("/compras/importacoes/previa/", {"empresa": "__nova__", "nova_empresa": "FABRICA FICTICIA",
                                                              "nova_empresa_tipo": "direto",
                                                              "proj_0": str(self.contrato.pk)})
        imp = ImportacaoOmie.objects.latest("quando")
        self.assertRedirects(r, f"/compras/importacoes/{imp.pk}/")
        self.assertEqual((imp.empresa, imp.usuario), ("FABRICA FICTICIA", self.suprimentos))
        self.assertEqual(EmpresaCompradora.objects.get(nome="FABRICA FICTICIA").tipo, "direto")
        r = self.client.get("/compras/importacoes/")
        self.assertContains(r, "FABRICA FICTICIA</b> atualizada <b>hoje")
        # classificação em lote
        item = ItemPedido.objects.get(pedido__numero="306")
        r = self.client.post("/compras/itens/?filtro=pendentes", {"sel": [str(item.pk)], "categoria_lote": "engenharia"})
        self.assertEqual(r.status_code, 302)
        item.refresh_from_db()
        self.assertEqual((item.categoria, item.origem_classificacao), ("engenharia", "manual"))
        self.assertContains(self.client.get("/compras/itens/?q=retrabalho&filtro=todos"), "SERVICO DE RETRABALHO")
        # aba do contrato é só consulta
        r = self.client.get(f"/contratos/{self.contrato.pk}/?aba=custos")
        for texto in ("Compras × budget", "O que foi comprado", "Aço (matéria-prima)", "Ver na Gestão de Custos"):
            self.assertContains(r, texto)
        self.assertNotContains(r, "Importar budget")
        self.assertNotContains(r, 'type="file"')
        # painel consolidado
        r = self.client.get("/custos/")
        self.assertContains(r, "Previsto × comprometido por categoria")
        self.assertContains(r, "Componentes (itens comerciais)")

    def test_paginas_abrem_para_cada_perfil_com_acesso(self):
        imp = self.cont["importacao"]
        for u in (self.diretoria, self.gestor, self.suprimentos, self.comercial, self.financeiro):
            self.client.force_login(u)
            for url in ("/compras/importacoes/", "/compras/budgets/", "/compras/itens/", "/compras/projetos/",
                        f"/compras/importacoes/{imp.pk}/", "/custos/?perspectiva=contrato",
                        "/custos/?perspectiva=empresa&base=original&medida=comprado",
                        f"/contratos/{self.contrato.pk}/?aba=custos"):
                self.assertEqual(self.client.get(url).status_code, 200, (u.username, url))
            self.client.get("/custos/?limpar=1")
        self.assertRedirects(self.client.get("/compras/"), "/compras/importacoes/")


class CarteiraBudgets(Cenario):
    def test_carteira_usa_o_mesmo_comprometido_do_painel(self):
        linhas = {l["c"].codigo: l for l in painel.carteira_budgets(Contrato.objects.all())}
        self.assertEqual(linhas["T1"]["compras"], self.ui({"contratos": [str(self.contrato.pk)]})["total"].comprometido)
        self.assertEqual(linhas["T-2"]["situacao"][0], "sem_budget")
        self.assertIn("importar o budget", linhas["T-2"]["pendencias"])
        self.assertEqual(linhas["T1"]["pendencias"], ["diferença para o resumo da planilha", "1 item(ns) a classificar"])
