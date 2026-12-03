"""Etapa 4a — budget de compras × pedidos de compra do Omie.

O budget de compras vem da planilha do orçamentista (layout "Budget Passado Compras").
Os pedidos vêm da exportação "Pedidos de Compra" do Omie (sem API), ligados ao contrato pelo campo Projeto.
Cada item de pedido recebe uma categoria de custo (a mesma do budget) e um grupo (o que ele é), por regras
fixas sobre a descrição (dominio/classificacao.py) ou pelo que já foi corrigido à mão para o mesmo produto ou
fornecedor. A correção manual sempre prevalece. A categoria contábil do Omie não é usada.
A exportação por pedido vira um item único; o relatório por item substitui esse item pelos reais.
"""
from django.conf import settings
from django.db import models
from django.utils import timezone

from contratos.models import DINHEIRO, QTD, Contrato
from core.models import Auditado, Organizacao


class Categoria(models.TextChoices):
    ACO = "aco", "Aço (matéria-prima)"
    USINAGEM = "usinagem", "Usinagem"
    COMPONENTES = "componentes", "Componentes (itens comerciais)"
    PINTURA = "pintura", "Pintura"
    ELETRICA = "eletrica", "Elétrica e automação"
    FABRICACAO = "fabricacao", "Fabricação"
    ENGENHARIA = "engenharia", "Engenharia"
    MONTAGEM_MO = "montagem_mo", "Montagem – mão de obra"
    MONTAGEM_DESPESAS = "montagem_despesas", "Montagem – despesas de campo"
    ICAMENTO = "icamento", "Equipamentos de içamento"
    LOCACOES = "locacoes", "Locações"
    FRETE = "frete", "Frete / logística"
    RETRABALHO = "retrabalho", "Retrabalho / RNC e garantia"
    OUTROS = "outros", "Outros"


class OrcamentoCompras(Auditado):
    """Uma importação do budget de compras. Só uma revisão vigente por contrato."""
    contrato = models.ForeignKey(Contrato, on_delete=models.CASCADE, related_name="orcamentos_compras")
    numero = models.PositiveSmallIntegerField("revisão")
    arquivo = models.CharField(max_length=200, blank=True)
    total_linhas = models.DecimalField("soma das linhas (baseline)", default=0, **DINHEIRO)
    total_resumo = models.DecimalField("total do resumo da planilha", default=0, **DINHEIRO)
    justificativa = models.TextField(blank=True, help_text="Diferença para o resumo ou motivo da revisão.")
    vigente = models.BooleanField(default=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    criado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")

    class Meta:
        verbose_name = "budget de compras"
        verbose_name_plural = "budgets de compras"
        ordering = ["contrato", "-numero"]
        constraints = [models.UniqueConstraint(fields=["contrato", "numero"], name="orcamento_compras_rev_unica")]

    def __str__(self):
        return f"{self.contrato.codigo} · budget de compras rev. {self.numero}"

    @property
    def diferenca_resumo(self):
        return self.total_resumo - self.total_linhas if self.total_resumo else 0


class LinhaOrcamento(Auditado):
    """Linha do budget. Criadas em lote na importação (sem uma auditoria por linha, como na EAP — D15)."""
    orcamento = models.ForeignKey(OrcamentoCompras, on_delete=models.CASCADE, related_name="linhas")
    ordem = models.PositiveIntegerField(default=0)
    secao = models.CharField("seção", max_length=80)
    equipamento = models.CharField("equipamento", max_length=200, blank=True,
                                   help_text="Equipamento da planilha do orçamentista (ex.: EQUIPAMENTO 1 – …).")
    codigo = models.CharField("código", max_length=30, blank=True)
    descricao = models.CharField("descrição", max_length=300)
    unidade = models.CharField(max_length=12, blank=True)
    quantidade = models.DecimalField(default=0, **QTD)
    peso_kg = models.DecimalField("peso (kg)", null=True, blank=True, **QTD)
    categoria = models.CharField(max_length=20, choices=Categoria.choices)
    grupo = models.CharField("grupo", max_length=80, blank=True,
                             help_text="Mesmo grupo da classificação das compras; vazio = budget não detalhado por grupo.")
    valor = models.DecimalField(default=0, **DINHEIRO)

    class Meta:
        verbose_name = "linha do budget de compras"
        verbose_name_plural = "linhas do budget de compras"
        ordering = ["orcamento", "ordem"]

    def contrato_auditoria(self):
        return self.orcamento.contrato_id

    def __str__(self):
        return f"{self.codigo} {self.descricao}"


class PedidoCompra(Auditado):
    """Pedido de compra do Omie. Chave: empresa compradora + número do pedido."""
    organizacao = models.ForeignKey(Organizacao, on_delete=models.PROTECT)
    contrato = models.ForeignKey(Contrato, on_delete=models.PROTECT, related_name="pedidos_compra")
    empresa = models.CharField("empresa compradora", max_length=200)
    numero = models.CharField("número", max_length=30)
    fornecedor = models.CharField(max_length=200)
    fornecedor_razao = models.CharField("razão social do fornecedor", max_length=200, blank=True)
    fornecedor_cnpj = models.CharField("CNPJ/CPF do fornecedor", max_length=20, blank=True)
    valor = models.DecimalField("valor total do pedido", default=0, **DINHEIRO)
    situacao = models.CharField("situação", max_length=60, blank=True)
    situacao_aprovacao = models.CharField("situação da aprovação", max_length=60, blank=True)
    etapa = models.CharField(max_length=60, blank=True)
    previsao_entrega = models.DateField("previsão de entrega", null=True, blank=True)
    categoria_omie = models.CharField("categoria no Omie", max_length=120, blank=True)
    projeto_omie = models.CharField("projeto no Omie", max_length=120)
    comprador = models.CharField(max_length=120, blank=True)
    incluido_em = models.DateTimeField("inclusão no Omie", null=True, blank=True)
    aprovado_em = models.DateTimeField("aprovação no Omie", null=True, blank=True)
    importado_em = models.DateTimeField("última alteração pela importação")

    class Meta:
        verbose_name = "pedido de compra"
        verbose_name_plural = "pedidos de compra"
        ordering = ["contrato", "-incluido_em", "numero"]
        constraints = [models.UniqueConstraint(fields=["organizacao", "empresa", "numero"],
                                               name="pedido_compra_unico")]

    def __str__(self):
        return f"Pedido {self.numero} · {self.fornecedor}"


class Origem(models.TextChoices):
    MANUAL = "manual", "manual"
    APRENDIDA = "aprendida", "aprendida (mesmo produto)"
    REGRA = "regra", "automática (descrição)"
    PEDIDO = "pedido", "do pedido sem detalhe"
    FORNECEDOR = "fornecedor", "aprendida (fornecedor)"


class ItemPedido(Auditado):
    """Item do pedido: é a unidade de classificação. Sintético = pedido importado sem o detalhe dos itens."""
    pedido = models.ForeignKey(PedidoCompra, on_delete=models.CASCADE, related_name="itens")
    ordem = models.PositiveIntegerField(default=0)
    item_omie = models.PositiveIntegerField("item no pedido (Omie)", null=True, blank=True,
                                            help_text="Sequência do item no pedido, quando o relatório traz a coluna Item.")
    sintetico = models.BooleanField("pedido sem detalhe de itens", default=False)
    codigo_produto = models.CharField("código do produto", max_length=60, blank=True)
    descricao = models.CharField("descrição", max_length=300)
    unidade = models.CharField(max_length=12, blank=True)
    quantidade = models.DecimalField(default=0, **QTD)
    quantidade_recebida = models.DecimalField("quantidade recebida", null=True, blank=True, **QTD)
    valor_unitario = models.DecimalField("valor unitário", null=True, blank=True, max_digits=17, decimal_places=4)
    valor = models.DecimalField(default=0, **DINHEIRO)
    categoria = models.CharField("categoria de custo", max_length=20, choices=Categoria.choices, blank=True,
                                 help_text="Vazio = a classificar.")
    grupo = models.CharField("grupo (o que é o item)", max_length=80, blank=True)
    origem_classificacao = models.CharField("origem da classificação", max_length=12, choices=Origem.choices,
                                            blank=True)
    classificado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                         related_name="+")
    classificado_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "item do pedido de compra"
        verbose_name_plural = "itens dos pedidos de compra"
        ordering = ["pedido", "ordem", "id"]

    def contrato_auditoria(self):
        return self.pedido.contrato_id

    def __str__(self):
        return f"{self.pedido.numero} · {self.descricao}"


class SugestaoCategoria(models.Model):
    """Correção manual guardada para o produto (categoria e grupo) e para o fornecedor (categoria).

    Vale para os próximos itens do mesmo produto antes das regras de descrição; o fornecedor só entra quando
    nenhuma regra reconhece o item. Pode ser preenchida à mão no admin.
    """
    class Tipo(models.TextChoices):
        PRODUTO = "produto", "Produto"
        FORNECEDOR = "fornecedor", "Fornecedor"

    organizacao = models.ForeignKey(Organizacao, on_delete=models.CASCADE)
    tipo = models.CharField(max_length=12, choices=Tipo.choices)
    chave = models.CharField(max_length=300, help_text="Produto: código ou descrição. Fornecedor: CNPJ ou nome.")
    categoria = models.CharField(max_length=20, choices=Categoria.choices)
    grupo = models.CharField(max_length=80, blank=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "classificação aprendida"
        verbose_name_plural = "classificações aprendidas"
        constraints = [models.UniqueConstraint(fields=["organizacao", "tipo", "chave"], name="sugestao_categoria_unica")]

    def __str__(self):
        return f"{self.get_tipo_display()} {self.chave} → {self.get_categoria_display()}"


class ProjetoOmie(Auditado):
    """Projeto do Omie → contrato. Sem contrato = "não importar" (ex.: Fábrica), lembrado nas próximas importações.
    Um contrato pode ter vários projetos (ex.: fabricação e montagem)."""
    organizacao = models.ForeignKey(Organizacao, on_delete=models.CASCADE)
    nome = models.CharField(max_length=120)
    contrato = models.ForeignKey(Contrato, null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="projetos_omie")
    atualizado_em = models.DateTimeField(auto_now=True)
    atualizado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                       related_name="+")

    class Meta:
        verbose_name = "projeto do Omie"
        verbose_name_plural = "projetos do Omie"
        ordering = ["nome"]
        constraints = [models.UniqueConstraint(fields=["organizacao", "nome"], name="projeto_omie_unico")]

    def __str__(self):
        return f"{self.nome} → {self.contrato.codigo if self.contrato else 'não importar'}"


class ImportacaoOmie(models.Model):
    """Registro de cada importação de pedidos (só inserção): mostra quando o Omie foi atualizado pela última vez."""
    organizacao = models.ForeignKey(Organizacao, on_delete=models.CASCADE)
    empresa = models.CharField("empresa compradora", max_length=200)
    quando = models.DateTimeField(default=timezone.now, db_index=True)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="+")
    arquivo = models.CharField(max_length=200, blank=True)
    formato = models.CharField(max_length=10)
    pedidos = models.PositiveIntegerField(default=0)
    itens = models.PositiveIntegerField(default=0)
    novos = models.PositiveIntegerField(default=0)
    atualizados = models.PositiveIntegerField(default=0)
    iguais = models.PositiveIntegerField(default=0)
    ignorados = models.PositiveIntegerField(default=0)
    sem_projeto = models.PositiveIntegerField("pedidos sem projeto", default=0)
    projetos_novos = models.PositiveIntegerField(default=0)
    projetos_sem_vinculo = models.PositiveIntegerField("projetos sem contrato", default=0)
    itens_classificados = models.PositiveIntegerField("itens classificados automaticamente", default=0)
    itens_pendentes = models.PositiveIntegerField("itens a classificar", default=0)
    divergencias = models.PositiveIntegerField("pedidos com itens que não fecham", default=0)
    detalhes = models.JSONField(default=dict, blank=True,
                                help_text="Projetos novos e sem contrato, divergências e avisos da leitura.")
    numeros = models.JSONField("pedidos no arquivo", default=list,
                               help_text="Números dos pedidos que vieram no arquivo (para achar os que sumiram).")

    class Meta:
        verbose_name = "importação do Omie"
        verbose_name_plural = "importações do Omie"
        ordering = ["-quando", "-id"]


class EmpresaCompradora(Auditado):
    """Empresa que emite os pedidos de compra no Omie. Lista controlada: hoje a I9TMG; pode incluir empresas de
    faturamento direto. O nome é guardado padronizado (sem pontuação nem sufixo societário) e é a chave dos pedidos."""
    class Tipo(models.TextChoices):
        PROPRIA = "propria", "Própria"
        FATURAMENTO_DIRETO = "direto", "Faturamento direto"

    organizacao = models.ForeignKey(Organizacao, on_delete=models.PROTECT)
    nome = models.CharField("nome padronizado", max_length=200)
    tipo = models.CharField(max_length=8, choices=Tipo.choices, default=Tipo.PROPRIA)
    ativa = models.BooleanField(default=True)

    class Meta:
        verbose_name = "empresa compradora"
        verbose_name_plural = "empresas compradoras"
        ordering = ["nome"]
        constraints = [models.UniqueConstraint(fields=["organizacao", "nome"], name="empresa_compradora_unica")]

    def __str__(self):
        return self.nome
