"""Faturamento: notas fiscais (com alocação por BM × bloco) e projeções.

- NotaFiscal: NF emitida por uma empresa faturadora. Sem integração: é digitada no app (D29).
- AlocacaoNF: quanto de cada NF cobre cada BM × bloco (muitos-para-muitos). O saldo do BM que ainda não tem
  NF continua na previsão como "BM aprovado, NF a emitir" — faturamento parcial sem perder valor (D30).
- Lancamento: projeções lançadas à mão. Os lançamentos "faturado" antigos foram migrados para NotaFiscal e
  ficam só como histórico (campo nota_fiscal); a previsão não os lê mais.
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from contratos.models import DINHEIRO, BlocoFaturamento, Contrato, EmpresaFaturadora
from core.models import Auditado, Organizacao


class NotaFiscal(Auditado):
    class Tipo(models.TextChoices):
        BM = "bm", "Medição (BM)"
        ADIANTAMENTO = "adiantamento", "Adiantamento"
        OUTRA = "outra", "Outra"

    class Status(models.TextChoices):
        EMITIDA = "emitida", "Emitida"
        CANCELADA = "cancelada", "Cancelada"

    contrato = models.ForeignKey(Contrato, on_delete=models.PROTECT, related_name="notas")
    empresa = models.ForeignKey(EmpresaFaturadora, null=True, on_delete=models.PROTECT, related_name="notas",
                                verbose_name="empresa emissora")
    tipo = models.CharField(max_length=15, choices=Tipo.choices, default=Tipo.BM)
    numero = models.CharField("nº da NF", max_length=30, blank=True)
    serie = models.CharField("série", max_length=10, blank=True)
    competencia = models.DateField("competência", help_text="Mês do faturamento (dia 1).")
    data_emissao = models.DateField("data de emissão", null=True, blank=True)
    valor = models.DecimalField("valor da NF (R$)", **DINHEIRO)
    descontos = models.DecimalField("descontos no recebimento (R$)", default=0, **DINHEIRO,
                                    help_text="Impostos retidos, retenção ou outros descontados no pagamento.")
    obs_descontos = models.CharField("motivo dos descontos", max_length=200, blank=True)
    data_recebimento = models.DateField("recebimento previsto", null=True, blank=True,
                                        help_text="Vazio: calculado pela condição de pagamento.")
    descricao = models.CharField("descrição", max_length=200, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.EMITIDA)
    cancelada_em = models.DateTimeField(null=True, blank=True)
    motivo_cancelamento = models.CharField(max_length=200, blank=True)

    class Meta:
        verbose_name = "nota fiscal"
        verbose_name_plural = "notas fiscais"
        ordering = ["contrato", "competencia", "id"]
        constraints = [
            models.UniqueConstraint(fields=["empresa", "serie", "numero"], condition=~models.Q(numero=""),
                                    name="nf_numero_unico_por_empresa"),
            models.CheckConstraint(condition=models.Q(valor__gte=0), name="nf_valor_nao_negativo"),
        ]

    def __str__(self):
        num = f"NF {self.numero}" if self.numero else "NF s/ nº"
        return f"{num} · {self.contrato.codigo} · {self.competencia:%m/%Y}"

    @property
    def valida(self):
        return self.status == self.Status.EMITIDA

    @property
    def valor_receber(self):
        return self.valor - self.descontos

    @property
    def recebido(self):
        return sum((r.valor for r in self.recebimentos.all() if r.status == Recebimento.Status.VALIDO),
                   type(self.valor)("0"))

    @property
    def saldo_a_receber(self):
        return self.valor_receber - self.recebido if self.valida else type(self.valor)("0")


class Recebimento(Auditado):
    """Recebimento efetivo de uma NF (D35). Parcial permitido; nunca apagado — corrige-se por estorno."""

    class Status(models.TextChoices):
        VALIDO = "valido", "Válido"
        ESTORNADO = "estornado", "Estornado"

    nf = models.ForeignKey("NotaFiscal", on_delete=models.PROTECT, related_name="recebimentos")
    data = models.DateField("data do recebimento")
    valor = models.DecimalField("valor recebido (R$)", **DINHEIRO)
    observacao = models.CharField("observação", max_length=200, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.VALIDO)
    estornado_em = models.DateTimeField(null=True, blank=True)
    motivo_estorno = models.CharField(max_length=200, blank=True)

    class Meta:
        verbose_name = "recebimento"
        ordering = ["nf", "data", "id"]
        constraints = [models.CheckConstraint(condition=models.Q(valor__gt=0), name="recebimento_valor_positivo")]

    def contrato_auditoria(self):
        return self.nf.contrato_id


class AlocacaoNF(Auditado):
    """Parte de uma NF que cobre um BM × bloco. Soma das alocações de uma NF de BM = valor da NF."""
    nf = models.ForeignKey(NotaFiscal, on_delete=models.PROTECT, related_name="alocacoes")
    bm = models.ForeignKey("medicoes.BM", on_delete=models.PROTECT, related_name="alocacoes_nf")
    bloco = models.ForeignKey(BlocoFaturamento, on_delete=models.PROTECT, related_name="alocacoes_nf")
    valor = models.DecimalField("valor alocado (R$)", **DINHEIRO)

    class Meta:
        verbose_name = "alocação de NF"
        verbose_name_plural = "alocações de NF"
        constraints = [
            models.UniqueConstraint(fields=["nf", "bm", "bloco"], name="alocacao_nf_unica"),
            models.CheckConstraint(condition=models.Q(valor__gt=0), name="alocacao_valor_positivo"),
        ]

    def contrato_auditoria(self):
        return self.bm.contrato_id

    def clean(self):
        if self.bm.contrato_id != self.nf.contrato_id:
            raise ValidationError("NF e BM de contratos diferentes.")


class Lancamento(Auditado):
    class Tipo(models.TextChoices):
        FATURADO = "faturado", "Faturado (NF emitida) — histórico, migrado para NotaFiscal"
        PROJECAO = "projecao", "Projeção"

    contrato = models.ForeignKey(Contrato, on_delete=models.PROTECT, related_name="lancamentos")
    tipo = models.CharField(max_length=10, choices=Tipo.choices, default=Tipo.PROJECAO)
    competencia = models.DateField("competência", help_text="Mês do faturamento (dia 1).")
    descricao = models.CharField("descrição", max_length=200)
    valor_nf = models.DecimalField("valor da NF / faturamento (R$)", default=0, **DINHEIRO)
    descontos = models.DecimalField("descontos no recebimento (R$)", default=0, **DINHEIRO,
                                    help_text="Adiantamento, retenção ou outros descontados no pagamento. "
                                              "Negativo = valor a mais no recebimento (ex.: liberação de retenção).")
    obs_descontos = models.CharField("motivo dos descontos", max_length=200, blank=True)
    bloco = models.ForeignKey(BlocoFaturamento, null=True, blank=True, on_delete=models.PROTECT,
                              related_name="lancamentos", verbose_name="empresa (bloco)")
    bm = models.ForeignKey("medicoes.BM", null=True, blank=True, on_delete=models.PROTECT,
                           related_name="lancamentos", verbose_name="BM faturado nesta NF")
    numero_nf = models.CharField("nº da NF", max_length=30, blank=True)
    data_nf = models.DateField("data da NF", null=True, blank=True)
    data_recebimento = models.DateField("recebimento previsto", null=True, blank=True,
                                        help_text="Vazio: calculado pela condição de pagamento.")
    recebido_em = models.DateField("recebido em", null=True, blank=True)
    nota_fiscal = models.ForeignKey(NotaFiscal, null=True, blank=True, on_delete=models.PROTECT,
                                    related_name="lancamentos_origem", help_text="NF criada na migração (D29).")

    class Meta:
        verbose_name = "lançamento de faturamento"
        verbose_name_plural = "lançamentos de faturamento"
        ordering = ["contrato", "competencia", "id"]

    def __str__(self):
        return f"{self.contrato.codigo} · {self.competencia:%m/%Y} · {self.descricao}"

    @property
    def valor_receber(self):
        return self.valor_nf - self.descontos


class PrevisaoVersao(Auditado):
    """Versão congelada da previsão. Nunca é alterada nem apagada (D33).

    Sem contrato: versão da carteira (R00, R01…), usada como "projetado" no Realizado × Projetado.
    Com contrato: baseline do contrato (B0, B1…, D42). Pode ser refeita; a nova vale a partir do mês
    seguinte e os meses anteriores continuam medidos contra a baseline que estava em vigor.
    """
    organizacao = models.ForeignKey(Organizacao, on_delete=models.PROTECT, related_name="versoes_previsao")
    contrato = models.ForeignKey(Contrato, null=True, blank=True, on_delete=models.PROTECT,
                                 related_name="versoes_previsao",
                                 help_text="Vazio = versão da carteira; preenchido = baseline do contrato.")
    nome = models.CharField(max_length=60, help_text="Ex.: R02 – baseline de implantação")
    baseline = models.BooleanField("é a baseline (projeção original aprovada)", default=False)
    motivo = models.CharField(max_length=300, blank=True)
    criada_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "versão da previsão"
        verbose_name_plural = "versões da previsão"
        ordering = ["organizacao", "criada_em"]
        constraints = [
            models.UniqueConstraint(fields=["organizacao", "nome"], condition=models.Q(contrato=None),
                                    name="versao_previsao_nome_unico"),
            models.UniqueConstraint(fields=["contrato", "nome"], name="versao_contrato_nome_unico"),
            models.UniqueConstraint(fields=["organizacao"], condition=models.Q(baseline=True, contrato=None),
                                    name="uma_baseline_por_organizacao"),
        ]

    def __str__(self):
        return self.nome

    def save(self, *args, **kwargs):
        if self.pk and type(self)._base_manager.filter(pk=self.pk).exists():
            raise ValidationError("Versão congelada não se altera: crie uma nova revisão.")
        return super().save(*args, **kwargs)


class PrevisaoVersaoLinha(models.Model):
    """Valor congelado: contrato × origem × mês de faturamento × mês de recebimento."""
    versao = models.ForeignKey(PrevisaoVersao, on_delete=models.PROTECT, related_name="linhas")
    contrato = models.ForeignKey(Contrato, on_delete=models.PROTECT, related_name="+")
    origem = models.CharField(max_length=30)
    competencia = models.DateField()
    mes_recebimento = models.DateField()
    faturamento = models.DecimalField(**DINHEIRO)
    recebimento = models.DecimalField(**DINHEIRO)

    class Meta:
        verbose_name = "linha de versão da previsão"
        indexes = [models.Index(fields=["versao", "competencia"]), models.Index(fields=["versao", "mes_recebimento"])]

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("Linha de versão congelada não se altera.")
        return super().save(*args, **kwargs)


class AlteracaoProjecao(models.Model):
    """Histórico da programação do faturamento (D43): cada mês alterado na aba Planejamento.

    Só aceita inserção, como o log de auditoria. Reprogramação de um mês para outro gera duas linhas
    (origem e destino), ligadas por competencia_relacionada e pelo mesmo lote.
    """
    contrato = models.ForeignKey(Contrato, on_delete=models.PROTECT, related_name="alteracoes_projecao")
    lote = models.UUIDField(null=True, blank=True, db_index=True)
    competencia = models.DateField("competência")
    competencia_relacionada = models.DateField("reprogramado de/para", null=True, blank=True)
    papel = models.CharField("papel na reprogramação", max_length=7, blank=True,
                             choices=[("origem", "saiu deste mês"), ("destino", "veio para este mês")])
    valor_anterior = models.DecimalField("valor anterior", **DINHEIRO)
    valor_novo = models.DecimalField("valor novo", **DINHEIRO)
    motivo = models.CharField(max_length=300, blank=True)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="+")
    criado_em = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "alteração da programação"
        verbose_name_plural = "histórico da programação"
        ordering = ["-criado_em", "-id"]

    def __str__(self):
        return f"{self.contrato.codigo} · {self.competencia:%m/%Y}: {self.valor_anterior} → {self.valor_novo}"

    @property
    def diferenca(self):
        return self.valor_novo - self.valor_anterior

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("O histórico da programação não se altera.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("O histórico da programação não se apaga.")
