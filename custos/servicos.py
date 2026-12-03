"""Resumo de compras × budget do contrato e alertas. Cálculo em dominio.calculos; aqui só a leitura do banco."""
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from django.utils import timezone

from custos.models import Categoria, ImportacaoOmie
from dominio import calculos as calc


@dataclass
class ResumoCompras:
    orcamento: object = None
    linhas: list = field(default_factory=list)
    total: object = None
    pedidos: list = field(default_factory=list)
    alertas: list = field(default_factory=list)
    a_classificar: int = 0
    comprado_por_grupo: list = field(default_factory=list)
    ultima: dict | None = None
    sem_situacao: Decimal = Decimal("0")
    projetos: list = field(default_factory=list)


def rotulo(categoria):
    return Categoria(categoria).label if categoria else "A classificar"


def resumo(contrato, hoje: date | None = None) -> ResumoCompras:
    hoje = hoje or timezone.localdate()
    r = ResumoCompras(orcamento=contrato.orcamentos_compras.filter(vigente=True).first())
    orcado = OrderedDict()
    if r.orcamento:
        por_cat = {}
        for cat, valor in r.orcamento.linhas.values_list("categoria", "valor"):
            por_cat[cat] = por_cat.get(cat, Decimal("0")) + valor
        orcado = OrderedDict((c, por_cat[c]) for c in Categoria.values if c in por_cat)

    from custos.importacao import ultima_importacao
    r.ultima = ultima_importacao(contrato.organizacao)
    r.projetos = list(contrato.projetos_omie.values_list("nome", flat=True))
    ultimas = {}  # números do último arquivo de cada empresa compradora
    for imp in ImportacaoOmie.objects.filter(organizacao=contrato.organizacao).only("empresa", "numeros")[:50]:
        ultimas.setdefault(imp.empresa, set(imp.numeros))
    partes, grupos = [], OrderedDict()
    atrasados, sem_valor, em_aprovacao, nao_fecha, sem_situacao, fora_do_arquivo = [], [], [], [], [], []
    for p in contrato.pedidos_compra.prefetch_related("itens").order_by("previsao_entrega", "numero"):
        itens = list(p.itens.all())
        conta = calc.pedido_conta(p.situacao, p.situacao_aprovacao)
        aprovado = calc.pedido_aprovado(p.situacao_aprovacao)
        atrasado = conta and calc.pedido_atrasado(p.situacao, p.previsao_entrega, hoje)
        pendentes = sum(1 for i in itens if not i.categoria)
        soma_itens = sum((i.valor for i in itens), Decimal("0"))
        r.pedidos.append({"p": p, "itens": itens, "conta": conta, "aprovado": aprovado, "atrasado": atrasado,
                          "pendentes": pendentes, "categorias": sorted({rotulo(i.categoria) for i in itens})})
        if not conta:
            continue
        for i in itens:
            cat = grupos.setdefault(rotulo(i.categoria), {"total": Decimal("0"), "n": 0, "grupos": OrderedDict()})
            g = cat["grupos"].setdefault(i.grupo or "Sem grupo", {"total": Decimal("0"), "itens": []})
            cat["total"] += i.valor
            cat["n"] += 1
            g["total"] += i.valor
            g["itens"].append((i, p))
        if not p.situacao_aprovacao:
            sem_situacao.append(p)
        no_ultimo = ultimas.get(p.empresa)
        if no_ultimo is not None and p.numero not in no_ultimo:
            fora_do_arquivo.append(p)
        r.a_classificar += pendentes
        partes.extend((cat, v, aprovado) for cat, v in calc.partes_do_pedido(p.valor, [(i.categoria, i.valor) for i in itens]))
        if atrasado:
            atrasados.append(p)
        if not p.valor:
            sem_valor.append(p)
        if not aprovado:
            em_aprovacao.append(p)
        if itens and soma_itens != p.valor:
            nao_fecha.append(p)
    r.linhas, r.total = calc.resumo_compras(orcado, partes)
    for nome, cat in sorted(grupos.items(), key=lambda x: (x[0] == "A classificar", -x[1]["total"])):
        cat["grupos"] = sorted(cat["grupos"].items(), key=lambda x: -x[1]["total"])
        r.comprado_por_grupo.append((nome, cat))
    for l in r.linhas:
        l.rotulo = rotulo(l.categoria)

    def alerta(texto, pedidos=(), valor=None):
        r.alertas.append({"texto": texto, "pedidos": ", ".join(p.numero for p in pedidos),
                          "valor": valor if valor is not None else sum((p.valor for p in pedidos), Decimal("0"))})

    if not r.orcamento:
        alerta("Contrato sem budget de compras: importe a planilha do orçamentista.", valor=Decimal("0"))
    if atrasados:
        alerta("Entrega atrasada", atrasados)
    if sem_valor:
        alerta("Pedido sem valor", sem_valor)
    if em_aprovacao:
        sem = [p for p in em_aprovacao if p.situacao_aprovacao]
        if sem:
            alerta("Pedido sem aprovação no Omie (conta como em aprovação)", sem)
    r.sem_situacao = sum((p.valor for p in sem_situacao), Decimal("0"))
    if sem_situacao:
        alerta(f"{len(sem_situacao)} pedido(s) sem Situação da Aprovação no arquivo do Omie (contam como em "
               "aprovação): inclua a coluna no relatório", valor=sum((p.valor for p in sem_situacao), Decimal("0")))
    if fora_do_arquivo:
        alerta("Pedidos que não vieram no último arquivo do Omie (cancelados ou fora do período exportado)",
               fora_do_arquivo)
    if r.a_classificar:
        sem_cat = next((l for l in r.linhas if l.categoria is None), None)
        alerta(f"{r.a_classificar} item(ns) a classificar", valor=sem_cat.comprometido if sem_cat else Decimal("0"))
    for l in r.linhas:
        if l.acima_do_budget:
            alerta(f"{l.rotulo}: pedidos acima do budget", valor=-l.saldo)
        elif l.fora_do_budget and r.orcamento:
            alerta(f"{l.rotulo}: compra sem budget nesta categoria", valor=l.comprometido)
    if nao_fecha:
        alerta("Soma dos itens diferente do valor do pedido (diferença fica a classificar)", nao_fecha)
    return r
