"""Telas da etapa 4a: importar budget de compras e pedidos do Omie, classificar itens."""
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from core.models import Organizacao
from core.permissoes import contrato_ou_404, contratos_visiveis, exigir, organizacao, pode
from custos import importacao
from custos.models import Categoria, ItemPedido, Origem
from dominio.calculos import RegraViolada

LIMITE_ITENS = 500


def _arquivo_excel(request):
    arquivo = request.FILES.get("arquivo")
    if arquivo and not arquivo.name.lower().endswith((".xlsx", ".xlsm")):
        messages.error(request, "Envie uma planilha .xlsx ou .xlsm (no Omie: exportar em Excel).")
        return None
    return arquivo


# --------------------------------------------------------------------------- budget de compras

@login_required
def importar_budget(request, pk):
    contrato = contrato_ou_404(request.user, pk)
    exigir(request.user, "gerir_compras")
    if request.method == "POST":
        arquivo = _arquivo_excel(request)
        if arquivo:
            try:
                previa = importacao.ler_budget(arquivo)
            except Exception:
                messages.error(request, "Não foi possível ler a planilha. Confira se é um arquivo do Excel válido.")
            else:
                previa["arquivo"] = arquivo.name
                request.session[f"budget_{pk}"] = previa
                return redirect("previa_budget", pk=pk)
    return render(request, "custos/importar_budget.html",
                  {"c": contrato, "vigente": contrato.orcamentos_compras.filter(vigente=True).first()})


@login_required
def previa_budget(request, pk):
    contrato = contrato_ou_404(request.user, pk)
    exigir(request.user, "gerir_compras")
    previa = request.session.get(f"budget_{pk}")
    if not previa:
        return redirect("importar_budget", pk=pk)
    justificativa = request.POST.get("justificativa", "")
    if request.method == "POST":
        for l in previa["linhas"]:
            cat = request.POST.get(f"cat_{l['idx']}")
            if cat in Categoria.values:
                l["categoria"] = cat
        request.session[f"budget_{pk}"] = previa
        if request.POST.get("acao") == "confirmar":
            try:
                orc = importacao.gravar_budget(contrato, previa, justificativa, request.user, previa.get("arquivo", ""))
            except RegraViolada as e:
                messages.error(request, str(e))
            else:
                del request.session[f"budget_{pk}"]
                messages.success(request, f"Budget de compras gravado: revisão {orc.numero}, "
                                          f"{len(previa['linhas'])} linhas.")
                return redirect(f"/contratos/{pk}/?aba=custos")
    total = sum((Decimal(l["valor"]) for l in previa["linhas"]), Decimal("0"))
    total_resumo = Decimal(previa["total_resumo"] or "0")
    return render(request, "custos/previa_budget.html", {
        "c": contrato, "previa": previa, "total": total, "total_resumo": total_resumo,
        "diferenca": (total_resumo - total) if total_resumo else Decimal("0"),
        "por_categoria": importacao.total_por_categoria(previa["linhas"]), "categorias": Categoria.choices,
        "revisao": contrato.orcamentos_compras.exists(), "justificativa": justificativa})


# --------------------------------------------------------------------------- pedidos do Omie

def _organizacao(usuario):
    org = organizacao(usuario)
    if org is None and usuario.is_superuser:
        org = Organizacao.objects.order_by("pk").first()
    return org


@login_required
def importar_pedidos(request):
    exigir(request.user, "gerir_compras")
    if request.method == "POST":
        arquivo = _arquivo_excel(request)
        if arquivo:
            try:
                dados = importacao.ler_pedidos(arquivo)
            except Exception:
                messages.error(request, "Não foi possível ler o arquivo. Confira se é a exportação do Omie em Excel.")
            else:
                dados["arquivo"] = arquivo.name
                request.session["pedidos_omie"] = dados
                return redirect("previa_pedidos")
    org = _organizacao(request.user)
    return render(request, "custos/importar_pedidos.html",
                  {"ultima": importacao.ultima_importacao(org) if org else None})


@login_required
def previa_pedidos(request):
    exigir(request.user, "gerir_compras")
    dados = request.session.get("pedidos_omie")
    org = _organizacao(request.user)
    if not dados or org is None:
        return redirect("importar_pedidos")
    contratos = list(contratos_visiveis(request.user).filter(organizacao=org).select_related("cliente"))
    por_pk = {str(c.pk): c for c in contratos}
    projetos, sem_projeto = importacao.resumo_projetos(dados)
    vinculos = importacao.vinculos_projetos(org, projetos.keys(), contratos)
    lista = list(projetos.items())
    empresa = request.POST.get("empresa") or importacao.empresa_padrao(org, dados.get("empresa", ""))
    if request.method == "POST":
        escolha = {}
        for n, (projeto, _) in enumerate(lista):
            contrato, origem = vinculos[projeto]
            # vínculo com contrato que o usuário não vê: mantém como está
            escolha[projeto] = contrato if origem == "sem_acesso" else por_pk.get(request.POST.get(f"proj_{n}", ""))
        try:
            cont = importacao.gravar_pedidos(org, dados, empresa, escolha, request.user, dados.get("arquivo", ""))
        except RegraViolada as e:
            messages.error(request, str(e))
            vinculos = {p: (escolha[p], vinculos[p][1]) for p in vinculos}
        else:
            del request.session["pedidos_omie"]
            messages.success(request, f"Pedidos do Omie: {cont['novos']} novos, {cont['atualizados']} atualizados, "
                                      f"{cont['iguais']} sem mudança, {cont['ignorados']} fora dos contratos · "
                                      f"{cont['classificados']} item(ns) classificados automaticamente.")
            return redirect("itens_compra")
    empresas = sorted(set(org.pedidocompra_set.values_list("empresa", flat=True)) |
                      {e.upper() for e in org.empresas.values_list("nome", flat=True)})
    linhas = [(n, p, info) + vinculos[p] for n, (p, info) in enumerate(lista)]
    linhas.sort(key=lambda x: (x[4] in ("salvo", "sem_acesso"), -x[2]["valor"]))  # novos primeiro
    return render(request, "custos/previa_pedidos.html", {
        "dados": dados, "projetos": linhas, "sem_projeto": sem_projeto, "contratos": contratos,
        "empresa": empresa, "empresas": empresas, "novos": sum(1 for l in linhas if l[4] not in ("salvo", "sem_acesso")),
        "total": sum((Decimal(p["valor"]) for p in dados["pedidos"]), Decimal("0")),
        "n_itens": sum(len(p["itens"] or []) for p in dados["pedidos"])})


# --------------------------------------------------------------------------- classificação dos itens

FILTROS = [("pendentes", "Só itens a classificar"), ("automaticas", "Classificados automaticamente (revisar)"),
           ("todos", "Todos os itens")]


@login_required
def itens(request):
    exigir(request.user, "ver_compras")
    contratos = contratos_visiveis(request.user)
    qs = (ItemPedido.objects.filter(pedido__contrato__in=contratos)
          .select_related("pedido", "pedido__contrato", "classificado_por")
          .order_by("pedido__contrato__codigo", "categoria", "grupo", "pedido__numero", "ordem"))
    contrato_id = request.GET.get("c", "")
    filtro = request.GET.get("filtro", "pendentes")
    if contrato_id.isdigit():
        qs = qs.filter(pedido__contrato_id=int(contrato_id))
    if filtro == "pendentes":
        qs = qs.filter(categoria="")
    elif filtro == "automaticas":
        qs = qs.exclude(categoria="").exclude(origem_classificacao=Origem.MANUAL)

    if request.method == "POST":
        exigir(request.user, "gerir_compras")
        alterados, orgs = 0, set()
        ids = [int(k[4:]) for k in request.POST if k.startswith("cat_") and k[4:].isdigit()]
        for item in ItemPedido.objects.filter(pk__in=ids, pedido__contrato__in=contratos).select_related("pedido"):
            cat = request.POST.get(f"cat_{item.pk}", "")
            if cat in Categoria.values and cat != item.categoria:  # só o que a pessoa mudou vira manual
                alterados += importacao.classificar(item, cat, request.user)
                orgs.add(item.pedido.organizacao_id)
        propagados = sum(importacao.reclassificar(o) for o in Organizacao.objects.filter(pk__in=orgs))
        messages.success(request, f"{alterados} item(ns) corrigidos à mão"
                                  + (f"; {propagados} outro(s) do mesmo produto ou fornecedor ajustados." if propagados else "."))
        return redirect(request.get_full_path())

    org = _organizacao(request.user)
    lista = list(qs[:LIMITE_ITENS])
    return render(request, "custos/itens.html", {
        "linhas": lista, "contratos": contratos.order_by("codigo"), "contrato_id": contrato_id, "filtro": filtro,
        "filtros": FILTROS, "categorias": Categoria.choices,
        "limite": LIMITE_ITENS if len(lista) == LIMITE_ITENS else None,
        "pode_classificar": pode(request.user, "gerir_compras"),
        "ultima": importacao.ultima_importacao(org) if org else None})
