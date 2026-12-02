"""Planejamento do faturamento do contrato (D42–D44): único lugar onde a projeção é editada.

A tela manda o valor final de cada mês alterado; aqui ele vira projeção (Lancamento) e cada mudança
fica no histórico (AlteracaoProjecao), com usuário, data, valor anterior e novo e o motivo (opcional, D43).
BM e NF nunca são lançados aqui: entram pelos próprios módulos e só aparecem na grade.
"""
from datetime import date

from django.db import transaction

from contratos.models import Contrato
from core.middleware import lote_atual
from core.permissoes import exigir
from dominio import calculos as calc
from dominio.calculos import RegraViolada
from faturamento.models import AlteracaoProjecao, Lancamento
from faturamento.servicos import mes

ZERO = calc.ZERO
DESCRICAO = "Projeção de faturamento"


def _ajustar(lanc, novo):
    lanc.descontos = calc.proporcional(lanc.descontos, novo, lanc.valor_nf)  # amortização etc. acompanham
    lanc.valor_nf = novo
    lanc.save()


def _aplicar(contrato, m, lancs, antigo, novo):
    """Leva as projeções do mês de `antigo` para `novo` mexendo o mínimo possível nos lançamentos."""
    if novo == 0:
        for l in lancs:
            l.delete()
        return
    if not lancs:
        bloco = contrato.blocos.filter(tipo="proprio").order_by("ordem", "id").first()
        Lancamento.objects.create(contrato=contrato, tipo=Lancamento.Tipo.PROJECAO, competencia=m,
                                  descricao=DESCRICAO, valor_nf=novo, bloco=bloco)
        return
    diferenca = novo - antigo
    if diferenca > 0:
        _ajustar(lancs[-1], lancs[-1].valor_nf + diferenca)
        return
    falta = -diferenca
    for l in reversed(lancs):
        tira = min(l.valor_nf, falta)
        if tira == l.valor_nf:
            l.delete()
        else:
            _ajustar(l, l.valor_nf - tira)
        falta -= tira
        if not falta:
            break


@transaction.atomic
def salvar(contrato, usuario, valores: dict, movimentos=(), motivo: str = "", hoje: date | None = None) -> int:
    """Grava o planejamento. `valores` = {mês: valor final da projeção}; `movimentos` = [(de, para, valor)]
    da ferramenta Reprogramar, só para ligar origem e destino no histórico. Devolve quantos meses mudaram."""
    exigir(usuario, "lancar_faturamento")
    contrato = Contrato.objects.select_for_update().get(pk=contrato.pk)
    if contrato.status == "encerrado":
        raise RegraViolada("Contrato encerrado: o planejamento não pode mais ser alterado.")
    hoje = mes(hoje or date.today())
    motivo = (motivo or "").strip()[:300]
    atuais = {}
    for l in contrato.lancamentos.filter(tipo=Lancamento.Tipo.PROJECAO).order_by("id"):
        atuais.setdefault(mes(l.competencia), []).append(l)

    relacionada = {}
    for de, para, valor in movimentos:
        de, para = mes(de), mes(para)
        if de == para or calc.dinheiro(valor) <= 0:
            continue
        if para < hoje:
            raise RegraViolada("Reprogramação só para o mês atual ou meses futuros.")
        relacionada.setdefault(de, (para, "origem"))
        relacionada.setdefault(para, (de, "destino"))

    alterados = 0
    valores = {mes(k): v for k, v in valores.items()}
    for m in sorted(valores):
        novo = calc.dinheiro(valores[m])
        if novo < 0:
            raise RegraViolada(f"{m:%m/%Y}: a projeção não pode ser negativa.")
        lancs = atuais.get(m, [])
        antigo = calc.dinheiro(sum((l.valor_nf for l in lancs), ZERO))
        if novo == antigo:
            continue
        if m < hoje and novo > antigo:
            raise RegraViolada(f"{m:%m/%Y} já passou: o valor não realizado só pode ser reprogramado para frente.")
        _aplicar(contrato, m, lancs, antigo, novo)
        AlteracaoProjecao.objects.create(
            contrato=contrato, lote=lote_atual(), competencia=m,
            competencia_relacionada=relacionada.get(m, (None, ""))[0], papel=relacionada.get(m, (None, ""))[1],
            valor_anterior=antigo, valor_novo=novo, motivo=motivo, usuario=usuario)
        alterados += 1
    return alterados


def distribuir(valor, meses) -> dict:
    """Parte iguais de `valor` para cada mês (a sobra de centavos no último): {mês: parte}."""
    meses = sorted({mes(m) for m in meses})
    return dict(zip(meses, calc.distribuir(valor, len(meses))))
