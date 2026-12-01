"""Notas fiscais: saldo a faturar por BM × empresa, emissão (com alocação) e cancelamento.

Sem integração com o Omie (D29): a NF é digitada no app, de preferência no momento em que o BM é liberado.
Faturamento parcial (D30): um BM pode ter várias NFs; o que falta faturar continua na previsão.
"""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from core.permissoes import exigir
from dominio import calculos as calc
from dominio.calculos import RegraViolada
from faturamento.models import AlocacaoNF, NotaFiscal
from medicoes import servicos as bm_servicos
from medicoes.models import BM

ZERO = Decimal("0")


@dataclass
class SaldoEmpresa:
    bloco: object
    a_faturar: Decimal
    faturado: Decimal

    @property
    def empresa(self):
        return self.bloco.empresa

    @property
    def saldo(self) -> Decimal:
        return calc.dinheiro(self.a_faturar - self.faturado)


def faturado_por_bloco(bm) -> dict[int, Decimal]:
    linhas = (AlocacaoNF.objects.filter(bm=bm, nf__status=NotaFiscal.Status.EMITIDA)
              .values("bloco_id").annotate(t=Sum("valor")))
    return {l["bloco_id"]: l["t"] for l in linhas}


def saldos_do_bm(bm) -> list[SaldoEmpresa]:
    """Quanto cada empresa ainda tem a faturar neste BM (só BM aprovado tem valor congelado)."""
    if bm.status not in BM.APROVADOS:
        return []
    faturado = faturado_por_bloco(bm)
    return [SaldoEmpresa(bloco, valor, calc.dinheiro(faturado.get(bloco.pk, ZERO)))
            for bloco, valor in bm_servicos.a_faturar_por_bloco(bm)]


def saldo_a_faturar(bm) -> Decimal:
    return calc.dinheiro(sum((s.saldo for s in saldos_do_bm(bm)), ZERO))


def _valor(v, nome) -> Decimal:
    try:
        v = calc.dinheiro(v)
    except Exception as e:  # noqa: BLE001
        raise RegraViolada(f"{nome}: valor inválido.") from e
    return v


@transaction.atomic
def emitir_nf(contrato, usuario, *, empresa, valor, competencia: date, numero="", serie="", data_emissao=None,
              descontos=ZERO, obs_descontos="", data_recebimento=None, descricao="", alocacoes=None,
              tipo=None) -> NotaFiscal:
    """Registra uma NF. alocacoes = [(bm, valor)]: a soma tem de ser o valor da NF e cada parte cabe no
    saldo da empresa naquele BM. Sem alocações, é NF de adiantamento ou outra (não abate BM)."""
    exigir(usuario, "lancar_faturamento")
    valor, descontos = _valor(valor, "Valor da NF"), _valor(descontos or 0, "Descontos")
    if valor <= 0:
        raise RegraViolada("O valor da NF precisa ser maior que zero.")
    if descontos < 0 or descontos > valor:
        raise RegraViolada("Os descontos no recebimento devem ficar entre zero e o valor da NF.")
    if empresa is None or empresa.organizacao_id != contrato.organizacao_id:
        raise RegraViolada("Escolha a empresa que emitiu a NF.")
    numero, serie = (numero or "").strip()[:30], (serie or "").strip()[:10]
    if numero and NotaFiscal.objects.filter(empresa=empresa, serie=serie, numero=numero).exists():
        raise RegraViolada(f"A NF {numero} da {empresa.nome} já está lançada.")
    alocacoes = [(b, _valor(v, "Valor alocado")) for b, v in (alocacoes or [])]
    if alocacoes and sum((v for _, v in alocacoes), ZERO) != valor:
        raise RegraViolada("A soma das partes da NF por BM precisa ser igual ao valor da NF.")
    partes = []
    for bm, v in alocacoes:
        bm = BM.objects.select_for_update().filter(pk=bm.pk, contrato=contrato).first()  # trava o BM
        if bm is None:
            raise RegraViolada("BM de outro contrato.")
        if bm.status != BM.Status.LIBERADO:
            raise RegraViolada(f"O {bm.rotulo} está {bm.get_status_display().lower()}: só BM liberado recebe NF.")
        saldo = next((s for s in saldos_do_bm(bm) if s.bloco.empresa_id == empresa.pk), None)
        if saldo is None:
            raise RegraViolada(f"A {empresa.nome} não fatura o {bm.rotulo}.")
        if v <= 0 or v > saldo.saldo:
            raise RegraViolada(f"{bm.rotulo}: a {empresa.nome} tem R$ {saldo.saldo:,.2f} a faturar; "
                               f"a NF pede R$ {v:,.2f}.".replace(",", "X").replace(".", ",").replace("X", "."))
        partes.append((bm, saldo.bloco, v))
    tipo = tipo or (NotaFiscal.Tipo.BM if partes else NotaFiscal.Tipo.OUTRA)
    if partes and tipo != NotaFiscal.Tipo.BM:
        raise RegraViolada("NF de adiantamento não é alocada a BM.")
    try:
        with transaction.atomic():
            nf = NotaFiscal.objects.create(
                contrato=contrato, empresa=empresa, tipo=tipo, numero=numero, serie=serie,
                competencia=competencia.replace(day=1), data_emissao=data_emissao, valor=valor, descontos=descontos,
                obs_descontos=(obs_descontos or "")[:200], data_recebimento=data_recebimento,
                descricao=(descricao or "")[:200])
    except IntegrityError:
        raise RegraViolada(f"A NF {numero} da {empresa.nome} já está lançada.")
    for bm, bloco, v in partes:
        AlocacaoNF.objects.create(nf=nf, bm=bm, bloco=bloco, valor=v)
    return nf


@transaction.atomic
def cancelar_nf(nf, usuario, motivo: str) -> NotaFiscal:
    """Cancela a NF: as alocações deixam de valer e o saldo do BM volta para a previsão."""
    exigir(usuario, "lancar_faturamento")
    nf = NotaFiscal.objects.select_for_update().get(pk=nf.pk)
    if nf.status == NotaFiscal.Status.CANCELADA:
        raise RegraViolada("Esta NF já está cancelada.")
    if not (motivo or "").strip():
        raise RegraViolada("Informe o motivo do cancelamento.")
    nf.status, nf.cancelada_em, nf.motivo_cancelamento = NotaFiscal.Status.CANCELADA, timezone.now(), motivo[:200]
    nf.save()
    return nf
