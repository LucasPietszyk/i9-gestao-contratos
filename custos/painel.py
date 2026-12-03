"""Gestão de Custos (Fase 1): fonte única dos indicadores de compras × budget.

O painel consolidado, a aba Custos do contrato, a carteira de budgets, a exportação e o JSON usam este módulo.
Nenhuma tela calcula: as regras estão em dominio.calculos (Consolidado, classe_da_compra, faixa_consumo).
Contrato de dados: docs/CONTRATO_DADOS_COMPRAS_CUSTOS.md.

Como soma: cada compra é classificada no nível contrato × categoria (prevista, não prevista ou de contrato sem
budget) antes de somar contratos; saldo e percentual usam só as previstas. Grupo só é comparável quando todo o
budget da categoria (em todos os contratos do recorte) está detalhado por grupo.
"""
from collections import OrderedDict, defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from django.utils import timezone

from custos.models import Categoria, ImportacaoOmie, ItemPedido, LinhaOrcamento, OrcamentoCompras, PedidoCompra
from dominio import calculos as calc

A_CLASSIFICAR = "a_classificar"
SEM_GRUPO = "Sem grupo"
DIFERENCA = "Diferença entre pedido e itens"
PERSPECTIVAS = OrderedDict([("categoria", "Categoria"), ("contrato", "Contrato"), ("cliente", "Cliente"),
                            ("segmento", "Segmento"), ("empresa", "Empresa compradora")])
BASES = OrderedDict([("vigente", "Budget vigente"), ("original", "Budget original")])
MEDIDAS = OrderedDict([("comprometido", "Comprometido (aprovado + em aprovação)"), ("comprado", "Comprado aprovado")])


def rotulo_categoria(cat):
    return Categoria(cat).label if cat and cat in Categoria.values else "A classificar"


def _ordem_categoria(cat):
    return Categoria.values.index(cat) if cat in Categoria.values else len(Categoria.values)


@dataclass
class Material:
    chave: str
    descricao: str
    codigo: str = ""
    unidade: str = ""
    quantidade: Decimal = Decimal("0")
    valores: calc.Consolidado = None
    pedidos: list = field(default_factory=list)


@dataclass
class Grupo:
    nome: str
    valores: calc.Consolidado
    materiais: OrderedDict = field(default_factory=OrderedDict)


@dataclass
class CategoriaNo:
    categoria: str | None
    valores: calc.Consolidado
    grupos: OrderedDict = field(default_factory=OrderedDict)
    grupo_comparavel: bool = False


# --------------------------------------------------------------------------- filtros

def filtrar_contratos(contratos, filtros):
    """contratos: queryset já limitado ao que o usuário enxerga. filtros: listas de ids/códigos."""
    qs = contratos.select_related("cliente", "cliente__segmento", "segmento")
    if filtros.get("contratos"):
        qs = qs.filter(pk__in=filtros["contratos"])
    if filtros.get("clientes"):
        qs = qs.filter(cliente_id__in=filtros["clientes"])
    if filtros.get("segmentos"):
        segs = [int(s) for s in filtros["segmentos"] if str(s).isdigit()]
        sem = "sem" in filtros["segmentos"]
        from django.db.models import Q
        cond = Q(segmento_id__in=segs) | Q(segmento__isnull=True, cliente__segmento_id__in=segs)
        if sem:
            cond |= Q(segmento__isnull=True, cliente__segmento__isnull=True)
        qs = qs.filter(cond)
    return qs


def ler_filtros(get):
    """Filtros da URL (seleção múltipla). Só ids numéricos e códigos conhecidos passam."""
    def lista(nome, numerico=True, extras=()):
        vals = [v for v in get.getlist(nome) if v]
        return [v for v in vals if (v.isdigit() if numerico else True) or v in extras]
    cats = [c for c in get.getlist("categoria") if c in Categoria.values or c == A_CLASSIFICAR]
    return {"contratos": lista("contrato"), "clientes": lista("cliente"), "segmentos": lista("segmento", extras=("sem",)),
            "categorias": cats}


# --------------------------------------------------------------------------- montagem

def _budget(contratos):
    """(vigente, original): {contrato_id: [(categoria, grupo, valor)]}; original = 1ª revisão."""
    vig, orig = defaultdict(list), defaultdict(list)
    for cid, cat, grupo, valor in (LinhaOrcamento.objects.filter(orcamento__contrato__in=contratos,
                                                                 orcamento__vigente=True)
                                   .values_list("orcamento__contrato_id", "categoria", "grupo", "valor")):
        vig[cid].append((cat, grupo, valor))
    primeiras = {}
    for oid, cid, numero in OrcamentoCompras.objects.filter(contrato__in=contratos).values_list("id", "contrato_id",
                                                                                                "numero"):
        if cid not in primeiras or numero < primeiras[cid][1]:
            primeiras[cid] = (oid, numero)
    for cid, cat, grupo, valor in (LinhaOrcamento.objects.filter(orcamento_id__in=[o for o, _ in primeiras.values()])
                                   .values_list("orcamento__contrato_id", "categoria", "grupo", "valor")):
        orig[cid].append((cat, grupo, valor))
    return vig, orig


def _compras(contratos, hoje):
    """Partes que contam, por contrato: (categoria|None, grupo, item|None, pedido, valor, aprovado).
    Inclui a diferença entre o valor do pedido e a soma dos itens (fica a classificar), para fechar com o Omie."""
    partes = defaultdict(list)
    info = {"atrasados": [], "sem_situacao": [], "cancelados": 0, "divergencias": [], "pedidos": 0}
    itens = defaultdict(list)
    for item in (ItemPedido.objects.filter(pedido__contrato__in=contratos)
                 .select_related("pedido").order_by("pedido_id", "ordem")):
        itens[item.pedido_id].append(item)
    for p in PedidoCompra.objects.filter(contrato__in=contratos):
        if not calc.pedido_conta(p.situacao, p.situacao_aprovacao):
            info["cancelados"] += 1
            continue
        info["pedidos"] += 1
        aprovado = calc.pedido_aprovado(p.situacao_aprovacao)
        if calc.pedido_atrasado(p.situacao, p.previsao_entrega, hoje):
            info["atrasados"].append(p)
        if not p.situacao_aprovacao:
            info["sem_situacao"].append(p)
        lista = itens.get(p.pk, [])
        soma = Decimal("0")
        for i in lista:
            partes[p.contrato_id].append((i.categoria or None, i.grupo or SEM_GRUPO, i, p, i.valor, aprovado))
            soma += i.valor
        if soma != p.valor:
            partes[p.contrato_id].append((None, DIFERENCA, None, p, p.valor - soma, aprovado))
            if lista:
                info["divergencias"].append(p)
    return partes, info


def custos_ui(contratos, filtros=None, base="vigente", medida="comprometido", perspectiva="categoria",
              hoje: date | None = None) -> dict:
    """Indicadores de compras × budget de um conjunto de contratos (já filtrado por acesso).

    Devolve um dicionário com objetos Consolidado (template) — use serializar() para JSON/exportação.
    """
    filtros = filtros or {}
    hoje = hoje or timezone.localdate()
    contratos = list(filtrar_contratos(contratos, filtros))
    cats_filtro = set(filtros.get("categorias") or [])

    def passa(cat):
        return not cats_filtro or (cat or A_CLASSIFICAR) in cats_filtro

    vig, orig = _budget(contratos)
    partes, info = _compras(contratos, hoje)

    total = calc.Consolidado("total", "Total")
    arvore = {}  # categoria -> CategoriaNo
    persp = OrderedDict()
    sem_budget_contratos, nao_previstas = [], []
    detalhe_grupo = defaultdict(lambda: True)  # categoria -> todo o budget tem grupo?

    def no_categoria(cat):
        if cat not in arvore:
            arvore[cat] = CategoriaNo(cat, calc.Consolidado(cat, rotulo_categoria(cat)))
        return arvore[cat]

    def no_grupo(cat_no, nome):
        if nome not in cat_no.grupos:
            cat_no.grupos[nome] = Grupo(nome, calc.Consolidado(nome, nome))
        return cat_no.grupos[nome]

    def chave_persp(c, p=None):
        seg = c.segmento_efetivo
        return {"categoria": None, "contrato": (c.pk, f"{c.codigo} · {c.titulo}"),
                "cliente": (c.cliente_id, c.cliente.razao_social),
                "segmento": (seg.pk if seg else 0, seg.nome if seg else "Sem segmento"),
                "empresa": (p.empresa if p else None, p.empresa if p else "")}[perspectiva]

    for c in contratos:
        orc_cat = defaultdict(Decimal)
        orc_orig_cat = defaultdict(Decimal)
        orc_grupo = defaultdict(Decimal)
        for cat, grupo, valor in vig.get(c.pk, []):
            if not passa(cat):
                continue
            orc_cat[cat] += valor
            if grupo:
                orc_grupo[(cat, grupo)] += valor
            else:
                detalhe_grupo[cat] = False
        for cat, grupo, valor in orig.get(c.pk, []):
            if passa(cat):
                orc_orig_cat[cat] += valor
        tem_budget = bool(vig.get(c.pk))
        if not tem_budget and partes.get(c.pk):
            sem_budget_contratos.append(c)
        # budget (orçado) na árvore e no total
        for cat in set(orc_cat) | set(orc_orig_cat):
            cn = no_categoria(cat)
            cn.valores.somar(calc.PREVISTO, orcado=orc_cat.get(cat, 0), orcado_original=orc_orig_cat.get(cat, 0))
            total.somar(calc.PREVISTO, orcado=orc_cat.get(cat, 0), orcado_original=orc_orig_cat.get(cat, 0))
            if perspectiva not in ("categoria", "empresa"):
                k = chave_persp(c)
                persp.setdefault(k, calc.Consolidado(k[0], k[1])).somar(
                    calc.PREVISTO, orcado=orc_cat.get(cat, 0), orcado_original=orc_orig_cat.get(cat, 0))
        for (cat, grupo), valor in orc_grupo.items():
            no_grupo(no_categoria(cat), grupo).valores.somar(calc.PREVISTO, orcado=valor)
        # compras
        np_contrato = Decimal("0")
        for cat, grupo, item, p, valor, aprovado in partes.get(c.pk, []):
            if not passa(cat):
                continue
            classe = calc.classe_da_compra(orc_cat.get(cat, 0), tem_budget)
            kw = {"comprado": valor} if aprovado else {"em_aprovacao": valor}
            cn = no_categoria(cat)
            cn.valores.somar(classe, **kw)
            total.somar(classe, **kw)
            g = no_grupo(cn, grupo)
            g.valores.somar(classe, **kw)
            mkey = (item.codigo_produto or calc._texto(item.descricao)) if item else f"pedido-{p.numero}"
            if mkey not in g.materiais:
                g.materiais[mkey] = Material(mkey, item.descricao if item and not item.sintetico else
                                             (item.descricao if item else f"Pedido {p.numero} – {DIFERENCA.lower()}"),
                                             item.codigo_produto if item else "", item.unidade if item else "",
                                             valores=calc.Consolidado(mkey, ""))
            m = g.materiais[mkey]
            m.valores.somar(classe, **kw)
            if item and not item.sintetico:
                m.quantidade += item.quantidade
            m.pedidos.append({"pedido": p, "contrato": c, "valor": valor, "aprovado": aprovado, "item": item,
                              "classe": classe})
            if classe == calc.NAO_PREVISTO and cat is not None:  # a classificar é qualidade da informação, não risco
                np_contrato += valor
            if perspectiva != "categoria":
                k = chave_persp(c, p)
                persp.setdefault(k, calc.Consolidado(k[0], k[1])).somar(classe, **kw)
        if np_contrato:
            nao_previstas.append((c, np_contrato))

    # comparação por grupo só onde todo o budget da categoria tem grupo
    categorias = []
    for cat in sorted(arvore, key=_ordem_categoria):
        cn = arvore[cat]
        cn.grupo_comparavel = bool(cn.valores.orcado) and detalhe_grupo[cat]
        for g in cn.grupos.values():
            g.valores.comparavel = cn.grupo_comparavel
            for m in g.materiais.values():
                m.valores.comparavel = False  # budget por material: Fase 3 (correspondência item orçado × comprado)
            g.materiais = OrderedDict(sorted(g.materiais.items(), key=lambda x: -x[1].valores.comprometido))
        cn.grupos = OrderedDict(sorted(cn.grupos.items(),
                                       key=lambda x: (x[0] in (SEM_GRUPO, DIFERENCA),
                                                      -(x[1].valores.orcado + x[1].valores.comprometido))))
        categorias.append(cn)

    if perspectiva == "empresa":
        for v in persp.values():
            v.comparavel = False  # o budget não se divide por empresa compradora
    linhas_persp = sorted(persp.values(), key=lambda v: -(v.orcado + v.comprometido))

    # barras Previsto × Comprado (larguras em % calculadas aqui, a tela só desenha)
    def base_de(v):
        return v.orcado_original if base == "original" else v.orcado

    def medida_de(v):
        return (v.comprado_previsto if medida == "comprado" else v.comprometido_previsto), \
               (v.comprado_nao_previsto if medida == "comprado" else v.nao_previsto)

    escala = max([max(base_de(cn.valores), sum(medida_de(cn.valores))) for cn in categorias] + [Decimal("1")])
    barras = []
    for cn in categorias:
        prev, nprev = medida_de(cn.valores)
        barras.append({"rotulo": cn.valores.rotulo, "valores": cn.valores, "base": base_de(cn.valores),
                       "medida": prev, "nao_previsto": nprev,
                       "w_base": float(base_de(cn.valores) / escala * 100),
                       "w_medida": float(prev / escala * 100), "w_nao_previsto": float(nprev / escala * 100),
                       "acima": prev > base_de(cn.valores) > 0})

    # itens a classificar dos pedidos que contam (cancelado/reprovado fica fora), dentro do recorte
    pendentes = [x for c in contratos for x in partes.get(c.pk, []) if x[2] is not None and x[0] is None
                 and passa(None)]
    ultimas = ultimas_importacoes(contratos[0].organizacao if contratos else None)
    return {
        "contratos": contratos,
        "filtros": filtros, "base": base, "medida": medida, "perspectiva": perspectiva,
        "total": total, "categorias": categorias, "barras": barras, "perspectivas": linhas_persp,
        "indicadores": {
            "categorias_acima": [cn for cn in categorias if cn.valores.acima_do_budget],
            "nao_previstas": nao_previstas,
            "contratos_sem_budget": sem_budget_contratos,
            "itens_a_classificar": len(pendentes),
            "valor_a_classificar": sum((x[4] for x in pendentes), Decimal("0")),
            "pedidos_atrasados": info["atrasados"],
            "pedidos_sem_situacao": info["sem_situacao"],
            "divergencias": info["divergencias"],
            "pedidos": info["pedidos"], "cancelados": info["cancelados"],
        },
        "ultimas_importacoes": ultimas,
        "hoje": hoje,
    }


def ultimas_importacoes(organizacao):
    """Última importação de cada empresa compradora, com dias desde a atualização."""
    if organizacao is None:
        return []
    vistas, res = set(), []
    for imp in ImportacaoOmie.objects.filter(organizacao=organizacao).select_related("usuario")[:200]:
        if imp.empresa in vistas:
            continue
        vistas.add(imp.empresa)
        res.append({"imp": imp, "dias": (timezone.localdate() - timezone.localtime(imp.quando).date()).days,
                    "numeros": set(imp.numeros)})
    return res


# --------------------------------------------------------------------------- carteira de budgets

def carteira_budgets(contratos):
    """Uma linha por contrato: budget original e vigente, revisão, data, responsável, situação e pendências."""
    contratos = list(contratos.select_related("cliente", "cliente__segmento", "segmento", "responsavel")
                     .order_by("codigo"))
    orcs = defaultdict(list)
    for o in OrcamentoCompras.objects.filter(contrato__in=contratos).order_by("numero"):
        orcs[o.contrato_id].append(o)
    compras = defaultdict(Decimal)  # comprometido: mesmo critério do painel (cancelado/reprovado não conta)
    for cid, valor, sit, apr in PedidoCompra.objects.filter(contrato__in=contratos).values_list(
            "contrato_id", "valor", "situacao", "situacao_aprovacao"):
        if calc.pedido_conta(sit, apr):
            compras[cid] += valor
    pend = defaultdict(int)
    for cid in ItemPedido.objects.filter(pedido__contrato__in=contratos, categoria="").values_list(
            "pedido__contrato_id", flat=True):
        pend[cid] += 1
    linhas = []
    for c in contratos:
        lista = orcs.get(c.pk, [])
        vigente = next((o for o in reversed(lista) if o.vigente), None)
        original = lista[0] if lista else None
        if not lista:
            situacao = ("sem_budget", "Sem budget" + (" (há compras)" if compras.get(c.pk) else ""))
        elif vigente and vigente.numero > 1:
            situacao = ("revisado", f"Revisado (rev. {vigente.numero})")
        else:
            situacao = ("original", "Original vigente")
        pendencias = []
        if not lista and compras.get(c.pk):
            pendencias.append("importar o budget")
        if vigente and vigente.diferenca_resumo:
            pendencias.append("diferença para o resumo da planilha")
        if pend.get(c.pk):
            pendencias.append(f"{pend[c.pk]} item(ns) a classificar")
        linhas.append({"c": c, "segmento": c.segmento_efetivo, "original": original, "vigente": vigente,
                       "variacao": (vigente.total_linhas - original.total_linhas) if vigente and original else None,
                       "compras": compras.get(c.pk, Decimal("0")), "situacao": situacao, "pendencias": pendencias})
    return linhas


# --------------------------------------------------------------------------- serialização (JSON e exportação)

CAMPOS = ("orcado", "orcado_original", "variacao_budget", "comprado", "em_aprovacao", "comprometido",
          "comprado_previsto", "em_aprovacao_previsto", "comprometido_previsto", "nao_previsto", "sem_budget",
          "saldo_apos_aprovados", "saldo_com_pendencias", "pct_comprado", "pct_comprometido", "desvio")


def valores(v: calc.Consolidado) -> dict:
    d = {"chave": v.chave if isinstance(v.chave, (str, int, type(None))) else str(v.chave), "rotulo": v.rotulo,
         "comparavel": v.comparavel, "tem_referencia": v.tem_referencia, "faixa": v.faixa[0],
         "faixa_rotulo": v.faixa[1]}
    for campo in CAMPOS:
        x = getattr(v, campo)
        d[campo] = None if x is None else str(x)
    return d


def serializar(ui: dict) -> dict:
    """custos_ui → JSON (Decimal como texto, datas ISO). Mesmos números da tela."""
    ind = ui["indicadores"]
    return {
        "base": ui["base"], "medida": ui["medida"], "perspectiva": ui["perspectiva"],
        "filtros": ui["filtros"], "contratos": [{"id": c.pk, "codigo": c.codigo} for c in ui["contratos"]],
        "total": valores(ui["total"]),
        "categorias": [{**valores(cn.valores), "grupo_comparavel": cn.grupo_comparavel,
                        "grupos": [{**valores(g.valores), "materiais": [
                            {**valores(m.valores), "descricao": m.descricao, "codigo": m.codigo, "unidade": m.unidade,
                             "quantidade": str(m.quantidade),
                             "pedidos": [{"numero": x["pedido"].numero, "contrato": x["contrato"].codigo,
                                          "fornecedor": x["pedido"].fornecedor, "valor": str(x["valor"]),
                                          "aprovado": x["aprovado"], "classe": x["classe"]} for x in m.pedidos]}
                            for m in g.materiais.values()]} for g in cn.grupos.values()]}
                       for cn in ui["categorias"]],
        "perspectivas": [valores(v) for v in ui["perspectivas"]],
        "barras": [{"rotulo": b["rotulo"], "base": str(b["base"]), "medida": str(b["medida"]),
                    "nao_previsto": str(b["nao_previsto"]), "w_base": round(b["w_base"], 2),
                    "w_medida": round(b["w_medida"], 2), "w_nao_previsto": round(b["w_nao_previsto"], 2),
                    "acima": b["acima"]} for b in ui["barras"]],
        "indicadores": {
            "categorias_acima": [cn.categoria for cn in ind["categorias_acima"]],
            "nao_previstas": [{"contrato": c.codigo, "valor": str(v)} for c, v in ind["nao_previstas"]],
            "contratos_sem_budget": [c.codigo for c in ind["contratos_sem_budget"]],
            "itens_a_classificar": ind["itens_a_classificar"], "valor_a_classificar": str(ind["valor_a_classificar"]),
            "pedidos_atrasados": [p.numero for p in ind["pedidos_atrasados"]],
            "pedidos_sem_situacao": len(ind["pedidos_sem_situacao"]),
            "divergencias": [p.numero for p in ind["divergencias"]],
            "pedidos": ind["pedidos"], "cancelados": ind["cancelados"],
        },
        "ultimas_importacoes": [{"empresa": u["imp"].empresa, "quando": u["imp"].quando.isoformat(),
                                 "dias": u["dias"]} for u in ui["ultimas_importacoes"]],
    }
