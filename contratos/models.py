"""Clientes, contratos, condições comerciais e estrutura analítica (EAP)."""
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from core.models import Auditado, Organizacao

DINHEIRO = dict(max_digits=15, decimal_places=2)
QTD = dict(max_digits=15, decimal_places=4)
PCT = dict(max_digits=7, decimal_places=4)


class EmpresaFaturadora(Auditado):
    """Empresa que emite NF nos contratos (I9TMG Projetos, PRAF Industrial ou outra). Cadastro aberto."""
    organizacao = models.ForeignKey(Organizacao, on_delete=models.PROTECT, related_name="empresas")
    nome = models.CharField(max_length=200)
    cnpj = models.CharField("CNPJ", max_length=20, blank=True)
    logo = models.BinaryField("logo", null=True, blank=True, editable=True,
                              help_text="PNG ou JPG usado no cabeçalho do BM.")
    logo_tipo = models.CharField(max_length=40, blank=True)
    ativa = models.BooleanField(default=True)

    class Meta:
        verbose_name = "empresa faturadora"
        verbose_name_plural = "empresas faturadoras"
        ordering = ["nome"]
        constraints = [models.UniqueConstraint(fields=["organizacao", "nome"], name="empresa_nome_unico")]

    def __str__(self):
        return self.nome


class Segmento(Auditado):
    """Segmento de mercado do cliente (D48): lista editável, usada nos filtros gerenciais."""
    organizacao = models.ForeignKey(Organizacao, on_delete=models.PROTECT)
    nome = models.CharField(max_length=80)
    ativo = models.BooleanField(default=True)

    class Meta:
        ordering = ["nome"]
        constraints = [models.UniqueConstraint(fields=["organizacao", "nome"], name="segmento_nome_unico")]

    def __str__(self):
        return self.nome


class Cliente(Auditado):
    organizacao = models.ForeignKey(Organizacao, on_delete=models.PROTECT)
    razao_social = models.CharField("razão social", max_length=200)
    cnpj = models.CharField("CNPJ", max_length=20, blank=True)
    unidade = models.CharField(max_length=120, blank=True)
    segmento = models.ForeignKey(Segmento, null=True, blank=True, on_delete=models.PROTECT, related_name="clientes")

    class Meta:
        ordering = ["razao_social"]
        constraints = [models.UniqueConstraint(fields=["organizacao", "cnpj", "unidade"], name="cliente_unico",
                                               condition=~models.Q(cnpj="")),
                       models.UniqueConstraint(fields=["organizacao", "razao_social", "unidade"],
                                               name="cliente_nome_unico", condition=models.Q(cnpj=""))]

    def __str__(self):
        return f"{self.razao_social}{' · ' + self.unidade if self.unidade else ''}"


class Contrato(Auditado):
    class Status(models.TextChoices):
        RASCUNHO = "rascunho", "Rascunho"
        VIGENTE = "vigente", "Vigente"
        ENCERRADO = "encerrado", "Encerrado"

    class ModeloBM(models.TextChoices):
        PADRAO = "padrao", "Padrão I9TMG"
        CLIENTE = "cliente", "Modelo do cliente"
        NENHUM = "nenhum", "Não usa BM (só NF)"

    organizacao = models.ForeignKey(Organizacao, on_delete=models.PROTECT)
    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT, related_name="contratos")
    codigo = models.CharField("código", max_length=40)
    titulo = models.CharField("título", max_length=200)
    projeto = models.CharField(max_length=200, blank=True)
    segmento = models.ForeignKey("Segmento", null=True, blank=True, on_delete=models.PROTECT, related_name="contratos",
                                 help_text="Preencha só se for diferente do segmento do cliente.")
    pedido_compra = models.CharField("pedido de compra", max_length=80, blank=True)
    responsavel = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="contratos_responsavel", verbose_name="responsável")
    moeda = models.CharField(max_length=3, default="BRL")
    data_inicio = models.DateField("início", null=True, blank=True)
    data_fim = models.DateField("término", null=True, blank=True)
    valor_bruto = models.DecimalField("valor bruto", default=0, **DINHEIRO)
    valor_liquido = models.DecimalField("valor líquido", default=0, **DINHEIRO)
    fd_saldo_a_realizar = models.DecimalField(
        "saldo de faturamento direto a realizar (R$)", null=True, blank=True, **DINHEIRO,
        help_text="Quanto do escopo ainda será faturado direto ao cliente por terceiros. Vazio: usa os itens "
                  "marcados como diretos na EAP. FD previsto = FD já realizado nos BMs + este saldo (D32).")
    custo_orcado = models.DecimalField("custo orçado (baseline)", default=0, **DINHEIRO,
                                       help_text="Visível só para Diretoria e Gestor.")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.RASCUNHO)
    modelo_bm = models.CharField("modelo de BM", max_length=10, choices=ModeloBM.choices, default=ModeloBM.PADRAO)
    local = models.CharField("local da obra", max_length=120, blank=True)
    assinatura_empresa = models.CharField("quem assina o BM pela empresa", max_length=120, blank=True)
    assinatura_cliente = models.CharField("quem assina o BM pelo cliente", max_length=120, blank=True)

    class Meta:
        ordering = ["codigo"]
        constraints = [models.UniqueConstraint(fields=["organizacao", "codigo"], name="contrato_codigo_unico")]

    def __str__(self):
        return f"{self.codigo} – {self.titulo}"

    def contrato_auditoria(self):
        return self.pk

    @property
    def segmento_efetivo(self):
        """Segmento do contrato; vazio = o do cliente (D48)."""
        return self.segmento or self.cliente.segmento

    def revisao_vigente(self):
        return self.revisoes.filter(aprovada=True).order_by("-numero").first()

    def itens_vigentes(self):
        revisao = self.revisao_vigente()
        return self.itens.filter(revisao=revisao) if revisao else self.itens.none()


class BlocoFaturamento(Auditado):
    """Parte do contrato faturada por uma empresa (ou paga direto pelo cliente ao fornecedor).

    Cada bloco tem seu adiantamento, amortização e retenção, como no eventograma da I9TMG.
    """
    class Tipo(models.TextChoices):
        PROPRIO = "proprio", "Faturamento próprio (NF da empresa)"
        DIRETO = "direto", "Faturamento direto (cliente paga o fornecedor)"

    contrato = models.ForeignKey(Contrato, on_delete=models.CASCADE, related_name="blocos")
    ordem = models.PositiveSmallIntegerField(default=1)
    nome = models.CharField(max_length=120, help_text="Como aparece no BM, ex.: I9TMG Projetos Industriais.")
    tipo = models.CharField(max_length=8, choices=Tipo.choices, default=Tipo.PROPRIO)
    empresa = models.ForeignKey(EmpresaFaturadora, null=True, blank=True, on_delete=models.PROTECT,
                                related_name="blocos", help_text="Quem emite a NF. Vazio no faturamento direto.")
    valor_adiantamento = models.DecimalField("adiantamento (R$)", default=0, **DINHEIRO)
    pct_amortizacao = models.DecimalField("amortização do adiantamento por BM (%)", default=0, **PCT)
    pct_retencao = models.DecimalField("retenção por BM (%)", default=0, **PCT)
    rotulo_retencao = models.CharField("nome da retenção no BM", max_length=80,
                                       default="Retenção contra entrega e databook")

    class Meta:
        verbose_name = "bloco de faturamento"
        verbose_name_plural = "blocos de faturamento"
        ordering = ["contrato", "ordem", "id"]

    def __str__(self):
        return self.nome

    @property
    def direto(self):
        return self.tipo == self.Tipo.DIRETO

    def clean(self):
        for campo in ("pct_amortizacao", "pct_retencao"):
            valor = getattr(self, campo)
            if valor < 0 or valor > 100:
                raise ValidationError({campo: "Percentual entre 0 e 100."})
        if self.tipo == self.Tipo.PROPRIO and not self.empresa_id:
            raise ValidationError({"empresa": "Informe a empresa que emite a NF deste bloco."})


class CondicaoComercial(Auditado):
    """Prazo de pagamento do contrato. Adiantamento e retenção ficam em cada bloco de faturamento."""
    contrato = models.OneToOneField(Contrato, on_delete=models.CASCADE, related_name="condicoes")
    prazo_dias = models.PositiveIntegerField("prazo de pagamento (dias após a NF)", default=30)
    dias_pagamento = models.JSONField("dias de pagamento", default=list, blank=True,
                                      help_text="0 = segunda … 4 = sexta. Vazio = qualquer dia.")
    regra_faturamento_direto = models.TextField("regra de faturamento direto", blank=True)
    impostos = models.TextField(blank=True)
    confirmada = models.BooleanField("condição confirmada com o contrato", default=False)

    class Meta:
        verbose_name = "condição comercial"
        verbose_name_plural = "condições comerciais"


class ContratoMembro(models.Model):
    contrato = models.ForeignKey(Contrato, on_delete=models.CASCADE, related_name="membros")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="contratos_membro")

    class Meta:
        verbose_name = "membro do contrato"
        verbose_name_plural = "membros do contrato"
        constraints = [models.UniqueConstraint(fields=["contrato", "usuario"], name="membro_unico")]

    def __str__(self):
        return f"{self.usuario} em {self.contrato.codigo}"


class ContratoRevisao(Auditado):
    class Origem(models.TextChoices):
        BASELINE = "baseline", "Baseline"
        ADITIVO = "aditivo", "Aditivo aprovado"

    contrato = models.ForeignKey(Contrato, on_delete=models.CASCADE, related_name="revisoes")
    numero = models.PositiveIntegerField("número")
    origem = models.CharField(max_length=10, choices=Origem.choices, default=Origem.BASELINE)
    descricao = models.CharField("descrição", max_length=200, blank=True)
    valor_total = models.DecimalField("valor total dos itens", default=0, **DINHEIRO)
    diferenca_comercial = models.DecimalField("diferença para o total comercial", default=0, **DINHEIRO)
    justificativa_diferenca = models.TextField("justificativa da diferença", blank=True)
    aprovada = models.BooleanField(default=False)
    aprovada_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "revisão do contrato"
        verbose_name_plural = "revisões do contrato"
        ordering = ["contrato", "numero"]
        constraints = [models.UniqueConstraint(fields=["contrato", "numero"], name="revisao_unica")]

    def __str__(self):
        return f"{self.contrato.codigo} rev. {self.numero} ({self.get_origem_display()})"


class ItemContrato(Auditado):
    class Criterio(models.TextChoices):
        QUANTIDADE = "quantidade", "Quantidade"
        PERCENTUAL = "percentual", "Percentual (incremental)"

    class Vinculo(models.TextChoices):
        PROPRIO = "proprio", "Faturamento próprio"
        DIRETO = "direto", "Faturamento direto"
        MISTO = "misto", "Misto"

    contrato = models.ForeignKey(Contrato, on_delete=models.CASCADE, related_name="itens")
    revisao = models.ForeignKey(ContratoRevisao, on_delete=models.PROTECT, related_name="itens")
    pai = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="filhos")
    nivel = models.PositiveSmallIntegerField(default=1)
    ordem = models.PositiveIntegerField(default=0)
    codigo = models.CharField("código", max_length=40)
    descricao = models.CharField("descrição", max_length=300)
    unidade = models.CharField(max_length=12, blank=True)
    quantidade = models.DecimalField(default=0, **QTD)
    preco_unitario = models.DecimalField("preço unitário", default=0, **DINHEIRO)
    valor = models.DecimalField(default=0, **DINHEIRO)
    criterio = models.CharField("critério de medição", max_length=12, choices=Criterio.choices,
                                default=Criterio.PERCENTUAL)
    vinculo_financeiro = models.CharField("vínculo financeiro", max_length=10, choices=Vinculo.choices,
                                          default=Vinculo.PROPRIO)
    bloco = models.ForeignKey(BlocoFaturamento, null=True, blank=True, on_delete=models.PROTECT,
                              related_name="itens", verbose_name="bloco de faturamento")

    class Meta:
        verbose_name = "item do contrato"
        verbose_name_plural = "itens do contrato (EAP)"
        ordering = ["revisao", "ordem"]
        constraints = [models.UniqueConstraint(fields=["revisao", "codigo"], name="item_codigo_unico")]

    def __str__(self):
        return f"{self.codigo} {self.descricao}"

    @property
    def eh_folha(self):
        if hasattr(self, "_eh_folha"):
            return self._eh_folha
        return not self.filhos.exists()

    def capacidade(self) -> Decimal:
        return self.quantidade if self.criterio == self.Criterio.QUANTIDADE else Decimal("100")
