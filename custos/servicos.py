"""Aba Custos do contrato (consulta). Os números vêm de custos.painel — os mesmos do painel consolidado filtrado
pelo contrato (teste de aceitação 16). Aqui só se juntam a lista de pedidos e os alertas do contrato."""
from decimal import Decimal

from contratos.models import Contrato
from custos import painel
from custos.models import Categoria
from dominio import calculos as calc


def rotulo(categoria):
    return Categoria(categoria).label if categoria else "A classificar"


def resumo(contrato, hoje=None) -> dict:
    ui = painel.custos_ui(Contrato.objects.filter(pk=contrato.pk), hoje=hoje)
    ind = ui["indicadores"]
    lista = list(contrato.orcamentos_compras.order_by("numero"))
    vigente = next((o for o in reversed(lista) if o.vigente), None)
    ultimas = {u["imp"].empresa: u for u in ui["ultimas_importacoes"]}
    atrasados = {p.pk for p in ind["pedidos_atrasados"]}
    pedidos, ausentes = [], []
    for p in contrato.pedidos_compra.prefetch_related("itens").order_by("previsao_entrega", "numero"):
        itens = list(p.itens.all())
        conta = calc.pedido_conta(p.situacao, p.situacao_aprovacao)
        ultima = ultimas.get(p.empresa)
        ausente = conta and ultima is not None and p.numero not in ultima["numeros"]
        if ausente:
            ausentes.append(p)
        pedidos.append({"p": p, "itens": itens, "conta": conta, "aprovado": calc.pedido_aprovado(p.situacao_aprovacao),
                        "atrasado": p.pk in atrasados, "ausente": ausente,
                        "pendentes": sum(1 for i in itens if not i.categoria),
                        "categorias": sorted({rotulo(i.categoria) for i in itens})})

    alertas = []

    def alerta(tipo, texto, pedidos=(), valor=None, link=""):
        alertas.append({"tipo": tipo, "texto": texto, "pedidos": ", ".join(p.numero for p in pedidos),
                        "valor": valor if valor is not None else sum((p.valor for p in pedidos), Decimal("0")),
                        "link": link})

    # risco financeiro
    if vigente is None:
        alerta("informacao", "Contrato sem budget de compras: a comparação fica sem referência.", valor=Decimal("0"),
               link="budgets")
    for cn in ind["categorias_acima"]:
        alerta("risco", f"{cn.valores.rotulo}: compras acima do budget", valor=cn.valores.desvio)
    for c, valor in ind["nao_previstas"]:
        alerta("risco", "Compras em categorias sem budget no contrato (não previstas)", valor=valor)
    if ind["pedidos_atrasados"]:
        alerta("risco", "Entrega atrasada", ind["pedidos_atrasados"])
    # qualidade da informação
    if ind["itens_a_classificar"]:
        alerta("informacao", f"{ind['itens_a_classificar']} item(ns) a classificar", valor=ind["valor_a_classificar"],
               link="itens")
    if ind["pedidos_sem_situacao"]:
        alerta("informacao", f"{len(ind['pedidos_sem_situacao'])} pedido(s) sem Situação da Aprovação no arquivo "
                             "do Omie (contam como em aprovação)", valor=sum((p.valor for p in ind["pedidos_sem_situacao"]),
                                                                          Decimal("0")))
    if ausentes:
        alerta("informacao", "Pedidos ausentes no último arquivo do Omie (não foram cancelados: confira se saíram "
                             "do período exportado ou se foram cancelados no Omie)", ausentes)
    if ind["divergencias"]:
        alerta("informacao", "Soma dos itens diferente do valor do pedido (diferença fica a classificar)",
               ind["divergencias"])
    return {"ui": ui, "orcamento": vigente, "original": lista[0] if lista else None, "pedidos": pedidos,
            "alertas": alertas, "projetos": list(contrato.projetos_omie.values_list("nome", flat=True)),
            "ultimas": ui["ultimas_importacoes"]}
