"""Previsão de faturamento e recebimento.

Cada valor carrega a sua origem, para separar o que é firme do que é estimativa:
  recebido        recebimento efetivo de NF (só na visão de recebimento; D35)
  faturado        NF emitida (NotaFiscal válida); na visão de recebimento, só o saldo ainda não recebido
  bm_aprovado     parte do BM aprovado/liberado ainda sem NF (saldo a faturar) — firme, vira NF
  bm_em_aprovacao BM em rascunho, revisão interna ou com o cliente — provável
  projecao        projeção lançada à mão (estimativa)
  projecao_a_reprogramar  parte da projeção que o BM do mês não cobriu (soma, mas pede reprogramação)

O BM do mês abate a projeção pelo valor (D23): a parte coberta vira "substituída" e não soma; a sobra fica no
mês como "a reprogramar". BM em rascunho não abate e não soma (aparece só como informação).
"""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from django.conf import settings

from dominio import calculos as calc
from faturamento.models import AlocacaoNF, Lancamento, NotaFiscal, Recebimento
from medicoes import servicos as bm_servicos
from medicoes.models import BM

ZERO = Decimal("0")
ORIGENS = [
    ("recebido", "Recebido"),
    ("faturado", "Faturado (NF emitida)"),
    ("bm_aprovado", "BM aprovado, NF a emitir"),
    ("bm_em_aprovacao", "BM em aprovação"),
    ("projecao", "Projeção"),
    ("projecao_a_reprogramar", "Projeção a reprogramar"),
]
FIRMES = {"recebido", "faturado", "bm_aprovado"}
NAO_SOMAM = {"projecao_substituida", "bm_rascunho"}
ROTULO = dict(ORIGENS) | {"projecao_substituida": "Projeção substituída pelo BM",
                          "bm_rascunho": "BM em rascunho (não soma; vale a projeção)"}


def dia_nf():
    return int(getattr(settings, "DIA_NF_PADRAO", 25))


def mes(d: date) -> date:
    return d.replace(day=1)


def somar_meses(d: date, n: int) -> date:
    a, m = divmod(d.month - 1 + n, 12)
    return date(d.year + a, m + 1, 1)


@dataclass
class Linha:
    contrato: object
    origem: str
    competencia: date
    descricao: str
    faturamento: Decimal
    recebimento: Decimal
    data_recebimento: date
    ref: object = None  # Lancamento ou BM
    recebido: bool = False

    @property
    def rotulo(self):
        return ROTULO[self.origem]

    @property
    def firme(self):
        return self.origem in FIRMES

    @property
    def soma(self):
        return self.origem not in NAO_SOMAM


def _prazo(contrato):
    cond = getattr(contrato, "condicoes", None)
    return (cond.prazo_dias if cond else 30), (cond.dias_pagamento if cond else [])


def data_recebimento(contrato, competencia, data_nf=None):
    prazo, dias = _prazo(contrato)
    base = data_nf or competencia.replace(day=min(dia_nf(), 28))
    return calc.vencimento(base, prazo, dias)


def mes_do_bm(b) -> date:
    """Mês em que o BM entra na previsão: a data prevista da NF, quando informada, move o BM (D36)."""
    return mes(b.data_prevista_faturamento) if b.data_prevista_faturamento else mes(b.competencia)


def linhas_do_contrato(contrato):
    linhas = []
    bms = list(contrato.bms.exclude(status__in=(BM.Status.DEVOLVIDO, BM.Status.ESTORNADO)))
    alocado = defaultdict(lambda: ZERO)  # bm_id -> soma das NFs válidas alocadas
    for a in AlocacaoNF.objects.filter(bm__contrato=contrato, nf__status=NotaFiscal.Status.EMITIDA):
        alocado[a.bm_id] += a.valor

    # Valor que cada mês já tem em BM (fora rascunho): é o que abate a projeção daquele mês.
    cobertura = defaultdict(lambda: ZERO)
    for b in bms:
        m = mes_do_bm(b)
        if b.status == BM.Status.RASCUNHO:
            valor = calc.dinheiro(bm_servicos.resumo_financeiro(b).liquido)
            linhas.append(Linha(contrato, "bm_rascunho", m, f"{b.rotulo} · rascunho", valor, valor,
                                data_recebimento(contrato, m), b))
            continue
        if b.status in BM.APROVADOS:
            total = calc.dinheiro(b.liquido or ZERO)
            cobertura[m] += total
            saldo = total - alocado[b.pk]  # o que já tem NF aparece nas linhas de faturado
            if saldo > 0:
                rotulo = "saldo a faturar" if alocado[b.pk] else b.get_status_display().lower()
                linhas.append(Linha(contrato, "bm_aprovado", m, f"{b.rotulo} · {rotulo}", saldo, saldo,
                                    data_recebimento(contrato, m, b.data_prevista_faturamento), b))
            continue
        valor = calc.dinheiro(bm_servicos.resumo_financeiro(b).liquido)
        cobertura[m] += valor
        linhas.append(Linha(contrato, "bm_em_aprovacao", m, f"{b.rotulo} · {b.get_status_display().lower()}",
                            valor, valor, data_recebimento(contrato, m, b.data_prevista_faturamento), b))
    meses_com_bm = {mes_do_bm(b) for b in bms if b.status != BM.Status.RASCUNHO}

    for nf in (contrato.notas.filter(status=NotaFiscal.Status.EMITIDA).prefetch_related("recebimentos")
               .order_by("competencia", "id")):
        quando = nf.data_recebimento or data_recebimento(contrato, nf.competencia, nf.data_emissao)
        desc = nf.descricao or (f"NF {nf.numero}" if nf.numero else "NF")
        linhas.append(Linha(contrato, "faturado", mes(nf.competencia), desc, calc.dinheiro(nf.valor),
                            calc.dinheiro(nf.saldo_a_receber), quando, nf, nf.saldo_a_receber <= 0))
        for r in nf.recebimentos.all():
            if r.status == Recebimento.Status.VALIDO:  # faturamento zero: só aparece na visão de recebimento
                linhas.append(Linha(contrato, "recebido", mes(nf.competencia), f"{desc} · recebido", ZERO,
                                    calc.dinheiro(r.valor), r.data, r, True))

    for l in contrato.lancamentos.filter(tipo=Lancamento.Tipo.PROJECAO).order_by("competencia", "id"):
        fat, receber = calc.dinheiro(l.valor_nf), calc.dinheiro(l.valor_receber)
        if not fat and not receber:
            continue  # projeção inteiramente reprogramada para outro mês
        quando = l.data_recebimento or data_recebimento(contrato, l.competencia, l.data_nf)
        m = mes(l.competencia)
        if m not in meses_com_bm:
            linhas.append(Linha(contrato, "projecao", m, l.descricao, fat, receber, quando, l))
            continue
        coberto = min(fat, cobertura[m])
        cobertura[m] -= coberto
        rec_coberto = calc.dinheiro(receber * coberto / fat) if fat else ZERO
        if coberto:
            linhas.append(Linha(contrato, "projecao_substituida", m, l.descricao, coberto, rec_coberto, quando, l))
        if fat - coberto:
            linhas.append(Linha(contrato, "projecao_a_reprogramar", m, f"{l.descricao} · não coberta pelo BM do mês",
                                fat - coberto, receber - rec_coberto, quando, l))
    return sorted(linhas, key=lambda x: (x.competencia, x.origem))


@dataclass
class Previsao:
    meses: list
    linhas_contrato: list  # [(contrato, {mes|"antes"|"depois": [Linha]})]
    totais: dict  # origem -> {chave: valor}
    visao: str

    def chaves(self):
        return ["antes"] + self.meses + ["depois"]


def montar(contratos, inicio: date, n_meses: int = 7, visao: str = "faturamento") -> Previsao:
    meses = [somar_meses(mes(inicio), i) for i in range(n_meses)]
    primeiro, ultimo = meses[0], meses[-1]

    def chave(linha):
        d = linha.competencia if visao == "faturamento" else mes(linha.data_recebimento)
        return "antes" if d < primeiro else "depois" if d > ultimo else d

    tabela, totais = [], defaultdict(lambda: defaultdict(lambda: ZERO))
    for c in contratos:
        celulas = defaultdict(list)
        for ln in linhas_do_contrato(c):
            k = chave(ln)
            celulas[k].append(ln)
            if ln.soma:
                totais[ln.origem][k] += ln.faturamento if visao == "faturamento" else ln.recebimento
        tabela.append((c, celulas))
    return Previsao(meses, tabela, totais, visao)


def valor(linhas, visao):
    return sum((l.faturamento if visao == "faturamento" else l.recebimento for l in linhas if l.soma), ZERO)
