"""Gestão de Compras (operação) e Gestão de Custos (consulta).

Gestão de Compras: importações do Omie (central, por empresa compradora), budgets comerciais (carteira e
importação por contrato), itens e classificação, projetos do Omie. Gestão de Custos: painel só de leitura.
Nenhuma view calcula indicador: tudo vem de custos.painel (e de dominio.calculos).
"""
import json
from decimal import Decimal
from io import BytesIO

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from contratos.models import Cliente, Contrato, Segmento
from core.models import Organizacao
from core.permissoes import contrato_ou_404, contratos_visiveis, exigir, organizacao, pode
from custos import importacao, painel
from custos.models import Categoria, EmpresaCompradora, ImportacaoOmie, ItemPedido, Origem, PedidoCompra, ProjetoOmie
from dominio.calculos import RegraViolada

POR_PAGINA = 50


def _arquivo_excel(request):
    arquivo = request.FILES.get("arquivo")
    if arquivo and not arquivo.name.lower().endswith((".xlsx", ".xlsm")):
        messages.error(request, "Envie uma planilha .xlsx ou .xlsm (no Omie: exportar em Excel).")
        return None
    return arquivo


def _organizacao(usuario):
    org = organizacao(usuario)
    if org is None and usuario.is_superuser:
        org = Organizacao.objects.order_by("pk").first()
    return org


# =========================================================================== Gestão de Compras › Importações

@login_required
def inicio(request):
    exigir(request.user, "ver_compras")
    return redirect("importar_pedidos")


@login_required
def importacoes(request):
    """Central de importações do Omie: uma importação por empresa compradora e arquivo alimenta todos os contratos."""
    exigir(request.user, "ver_compras")
    org = _organizacao(request.user)
    if request.method == "POST":
        exigir(request.user, "gerir_compras")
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
    historico = Paginator(ImportacaoOmie.objects.filter(organizacao=org).select_related("usuario"), 20)
    return render(request, "custos/importacoes.html", {
        "aba_compras": "importacoes", "ultimas": painel.ultimas_importacoes(org),
        "historico": historico.get_page(request.GET.get("pagina")), "ultima": importacao.ultima_importacao(org)
        if org else None})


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
    empresas = list(EmpresaCompradora.objects.filter(organizacao=org, ativa=True))
    empresa = request.POST.get("empresa") or importacao.empresa_padrao(org, dados.get("empresa", ""))
    if request.method == "POST":
        escolha = {}
        for n, (projeto, _) in enumerate(lista):
            contrato, origem = vinculos[projeto]
            # vínculo com contrato que o usuário não vê: mantém como está
            escolha[projeto] = contrato if origem == "sem_acesso" else por_pk.get(request.POST.get(f"proj_{n}", ""))
        try:
            with transaction.atomic():  # empresa nova só fica cadastrada se a importação gravar
                if request.POST.get("empresa") == "__nova__":
                    empresa = importacao.cadastrar_empresa(org, request.POST.get("nova_empresa", ""),
                                                           request.POST.get("nova_empresa_tipo", "propria"))
                cont = importacao.gravar_pedidos(org, dados, empresa, escolha, request.user, dados.get("arquivo", ""))
        except RegraViolada as e:
            messages.error(request, str(e))
            vinculos = {p: (escolha[p], vinculos[p][1]) for p in vinculos}
        else:
            del request.session["pedidos_omie"]
            messages.success(request, "Importação concluída. Confira o resultado abaixo.")
            return redirect("resultado_importacao", pk=cont["importacao"].pk)
    linhas = [(n, p, info) + vinculos[p] for n, (p, info) in enumerate(lista)]
    linhas.sort(key=lambda x: (x[4] in ("salvo", "sem_acesso"), -x[2]["valor"]))  # novos primeiro
    return render(request, "custos/previa_pedidos.html", {
        "aba_compras": "importacoes", "dados": dados, "projetos": linhas, "sem_projeto": sem_projeto,
        "contratos": contratos, "empresa": empresa if isinstance(empresa, str) else empresa.nome,
        "empresas": empresas, "lida": importacao.empresa_canonica(dados.get("empresa", "")),
        "tipos_empresa": EmpresaCompradora.Tipo.choices,
        "novos": sum(1 for l in linhas if l[4] not in ("salvo", "sem_acesso")),
        "total": sum((Decimal(p["valor"]) for p in dados["pedidos"]), Decimal("0")),
        "n_itens": sum(len(p["itens"] or []) for p in dados["pedidos"])})


@login_required
def resultado_importacao(request, pk):
    exigir(request.user, "ver_compras")
    imp = ImportacaoOmie.objects.filter(organizacao=_organizacao(request.user), pk=pk).select_related("usuario").first()
    if imp is None:
        raise Http404("Importação não encontrada.")
    # divergências só dos pedidos de contratos que a pessoa enxerga (valores de outros contratos ficam ocultos)
    visiveis = set(PedidoCompra.objects.filter(organizacao=imp.organizacao, empresa=imp.empresa,
                                               contrato__in=contratos_visiveis(request.user))
                   .values_list("numero", flat=True))
    todas = (imp.detalhes or {}).get("divergencias", [])
    divergencias = [d for d in todas if d["numero"] in visiveis]
    return render(request, "custos/resultado_importacao.html", {
        "aba_compras": "importacoes", "imp": imp, "divergencias": divergencias,
        "divergencias_ocultas": len(todas) - len(divergencias)})


# =========================================================================== Gestão de Compras › Budgets comerciais

@login_required
def budgets(request):
    exigir(request.user, "ver_compras")
    return render(request, "custos/budgets.html", {
        "aba_compras": "budgets", "linhas": painel.carteira_budgets(contratos_visiveis(request.user)
                                                                  .exclude(status="encerrado")),
        "pode_importar": pode(request.user, "importar_budget")})


@login_required
def importar_budget(request, pk):
    contrato = contrato_ou_404(request.user, pk)
    exigir(request.user, "importar_budget")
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
    return render(request, "custos/importar_budget.html", {
        "aba_compras": "budgets", "c": contrato, "vigente": contrato.orcamentos_compras.filter(vigente=True).first()})


@login_required
def previa_budget(request, pk):
    contrato = contrato_ou_404(request.user, pk)
    exigir(request.user, "importar_budget")
    previa = request.session.get(f"budget_{pk}")
    if not previa:
        return redirect("importar_budget", pk=pk)
    justificativa = request.POST.get("justificativa", "")
    if request.method == "POST":
        for l in previa["linhas"]:
            cat = request.POST.get(f"cat_{l['idx']}")
            if cat in Categoria.values and cat != l["categoria"]:
                importacao.ajustar_categoria(l, cat)
        request.session[f"budget_{pk}"] = previa
        if request.POST.get("acao") == "confirmar":
            try:
                orc = importacao.gravar_budget(contrato, previa, justificativa, request.user, previa.get("arquivo", ""))
            except RegraViolada as e:
                messages.error(request, str(e))
            else:
                del request.session[f"budget_{pk}"]
                messages.success(request, f"Budget de compras de {contrato.codigo} gravado: revisão {orc.numero}, "
                                          f"{len(previa['linhas'])} linhas.")
                return redirect("budgets_compras")
    total = sum((Decimal(l["valor"]) for l in previa["linhas"]), Decimal("0"))
    total_resumo = Decimal(previa["total_resumo"] or "0")
    return render(request, "custos/previa_budget.html", {
        "aba_compras": "budgets", "c": contrato, "previa": previa, "total": total, "total_resumo": total_resumo,
        "diferenca": (total_resumo - total) if total_resumo else Decimal("0"),
        "por_categoria": importacao.total_por_categoria(previa["linhas"]), "categorias": Categoria.choices,
        "revisao": contrato.orcamentos_compras.exists(), "justificativa": justificativa})


# =========================================================================== Gestão de Compras › Itens

FILTROS_ITENS = [("pendentes", "A classificar"), ("automaticas", "Classificados automaticamente (revisar)"),
                 ("manuais", "Corrigidos à mão"), ("todos", "Todos")]


@login_required
def itens(request):
    exigir(request.user, "ver_compras")
    contratos = contratos_visiveis(request.user)
    qs = (ItemPedido.objects.filter(pedido__contrato__in=contratos)
          .select_related("pedido", "pedido__contrato", "classificado_por")
          .order_by("pedido__contrato__codigo", "categoria", "grupo", "pedido__numero", "ordem"))
    contrato_id = request.GET.get("c", "")
    filtro = request.GET.get("filtro", "pendentes")
    busca = request.GET.get("q", "").strip()
    categoria = request.GET.get("categoria", "")
    if contrato_id.isdigit():
        qs = qs.filter(pedido__contrato_id=int(contrato_id))
    if filtro == "pendentes":
        qs = qs.filter(categoria="")
    elif filtro == "automaticas":
        qs = qs.exclude(categoria="").exclude(origem_classificacao=Origem.MANUAL)
    elif filtro == "manuais":
        qs = qs.filter(origem_classificacao=Origem.MANUAL)
    if categoria in Categoria.values:
        qs = qs.filter(categoria=categoria)
    if busca:
        qs = qs.filter(Q(descricao__icontains=busca) | Q(codigo_produto__icontains=busca) |
                       Q(pedido__fornecedor__icontains=busca) | Q(pedido__numero=busca.lstrip("0")) |
                       Q(grupo__icontains=busca))

    if request.method == "POST":
        exigir(request.user, "gerir_compras")
        alterados, orgs = 0, set()
        lote = request.POST.get("categoria_lote", "")
        marcados = {int(x) for x in request.POST.getlist("sel") if x.isdigit()}
        ids = {int(k[4:]) for k in request.POST if k.startswith("cat_") and k[4:].isdigit()} | marcados
        for item in ItemPedido.objects.filter(pk__in=ids, pedido__contrato__in=contratos).select_related("pedido"):
            cat = lote if (item.pk in marcados and lote in Categoria.values) else request.POST.get(f"cat_{item.pk}", "")
            if cat in Categoria.values and cat != item.categoria:  # só o que a pessoa mudou vira manual
                alterados += importacao.classificar(item, cat, request.user)
                orgs.add(item.pedido.organizacao_id)
        propagados = sum(importacao.reclassificar(o) for o in Organizacao.objects.filter(pk__in=orgs))
        messages.success(request, f"{alterados} item(ns) corrigidos à mão"
                                  + (f"; {propagados} outro(s) do mesmo produto ajustados." if propagados else "."))
        return redirect(request.get_full_path() + "#lista")

    pagina = Paginator(qs, POR_PAGINA).get_page(request.GET.get("pagina"))
    params = request.GET.copy()
    params.pop("pagina", None)
    org = _organizacao(request.user)
    return render(request, "custos/itens.html", {
        "aba_compras": "itens", "pagina": pagina, "params": params.urlencode(), "total_itens": pagina.paginator.count,
        "contratos": contratos.order_by("codigo"), "contrato_id": contrato_id, "filtro": filtro, "busca": busca,
        "categoria": categoria, "filtros": FILTROS_ITENS, "categorias": Categoria.choices,
        "pode_classificar": pode(request.user, "gerir_compras"),
        "ultima": importacao.ultima_importacao(org) if org else None})


# =========================================================================== Gestão de Compras › Projetos do Omie

@login_required
def projetos(request):
    exigir(request.user, "ver_compras")
    org = _organizacao(request.user)
    visiveis = {c.pk: c for c in contratos_visiveis(request.user).filter(organizacao=org)}
    lista = list(ProjetoOmie.objects.filter(organizacao=org).select_related("contrato", "atualizado_por"))
    if request.method == "POST":
        exigir(request.user, "gerir_compras")
        mudou = 0
        try:
            for proj in lista:
                chave = f"proj_{proj.pk}"
                if chave not in request.POST or (proj.contrato_id and proj.contrato_id not in visiveis):
                    continue
                novo = visiveis.get(int(request.POST[chave])) if request.POST[chave].isdigit() else None
                if (novo.pk if novo else None) == proj.contrato_id:
                    continue
                pedidos = list(PedidoCompra.objects.filter(organizacao=org, projeto_omie=proj.nome))
                if novo is None and pedidos:
                    raise RegraViolada(f"{proj.nome}: há {len(pedidos)} pedido(s) já importados no contrato "
                                       f"{proj.contrato.codigo}. Para deixar de importar, ligue a outro contrato.")
                for p in pedidos:  # move os pedidos já importados junto com o projeto
                    p.contrato = novo
                    p.save()
                proj.contrato, proj.atualizado_por = novo, request.user
                proj.save()
                mudou += 1
        except RegraViolada as e:
            messages.error(request, str(e))
        else:
            messages.success(request, f"{mudou} vínculo(s) atualizados.")
        return redirect("projetos_omie")
    resumo = {r["projeto_omie"]: r for r in PedidoCompra.objects.filter(organizacao=org)
              .values("projeto_omie").annotate(n=Count("id"), total=Sum("valor"))}
    linhas = []
    for p in lista:
        editavel = not p.contrato_id or p.contrato_id in visiveis
        linhas.append({"p": p, "editavel": editavel,  # contrato sem acesso: não mostra quantidade nem valor
                       "pedidos": resumo.get(p.nome, {}).get("n", 0) if editavel else None,
                       "valor": resumo.get(p.nome, {}).get("total") if editavel else None})
    linhas.sort(key=lambda l: (l["p"].contrato_id is not None, l["p"].nome))
    return render(request, "custos/projetos.html", {
        "aba_compras": "projetos", "linhas": linhas, "contratos": sorted(visiveis.values(), key=lambda c: c.codigo),
        "pode_editar": pode(request.user, "gerir_compras")})


# =========================================================================== Gestão de Custos (consulta)

CHAVE_FILTROS = "filtros_gestao_custos"


@login_required
def painel_custos(request):
    """Painel consolidado só de leitura. Filtros ficam guardados na sessão durante a navegação."""
    exigir(request.user, "ver_compras")
    if request.GET.get("limpar"):
        request.session.pop(CHAVE_FILTROS, None)
        return redirect("painel_custos")
    consulta = request.GET.copy()
    formato = consulta.pop("formato", [""])[0]
    if not consulta and request.session.get(CHAVE_FILTROS) and not formato:
        return redirect(reverse("painel_custos") + "?" + request.session[CHAVE_FILTROS])
    if consulta:
        request.session[CHAVE_FILTROS] = consulta.urlencode()
    filtros = painel.ler_filtros(request.GET)
    base = request.GET.get("base", "vigente") if request.GET.get("base") in painel.BASES else "vigente"
    medida = request.GET.get("medida") if request.GET.get("medida") in painel.MEDIDAS else "comprometido"
    perspectiva = request.GET.get("perspectiva") if request.GET.get("perspectiva") in painel.PERSPECTIVAS else "categoria"
    visiveis = contratos_visiveis(request.user).exclude(status="encerrado")
    ui = painel.custos_ui(visiveis, filtros, base, medida, perspectiva)
    if formato == "json":
        return JsonResponse(painel.serializar(ui), json_dumps_params={"ensure_ascii": False})
    if formato == "xlsx":
        return _exportar_xlsx(ui)
    org = _organizacao(request.user)
    return render(request, "custos/painel.html", {
        "ui": ui, "opcoes": {
            "contratos": visiveis.select_related("cliente").order_by("codigo"),
            "clientes": Cliente.objects.filter(contratos__in=visiveis).distinct().order_by("razao_social"),
            "segmentos": Segmento.objects.filter(organizacao=org).order_by("nome") if org else [],
            "categorias": list(Categoria.choices) + [(painel.A_CLASSIFICAR, "A classificar")]},
        "bases": painel.BASES, "medidas": painel.MEDIDAS, "perspectivas": painel.PERSPECTIVAS,
        "consulta": request.GET.urlencode()})


def _exportar_xlsx(ui):
    """Mesmos números da tela (valores de custos_ui), sem fórmulas próprias."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = "Previsto x Comprado"
    cab = ["Nível", "Categoria", "Grupo", "Material", "Budget vigente", "Budget original", "Comprado aprovado",
           "Em aprovação", "Comprometido", "Não previsto", "Contrato sem budget", "Saldo considerando pendências",
           "% comprometido", "Situação"]
    ws.append(cab)
    for c in ws[1]:
        c.font = Font(bold=True)

    def num(x):
        return x  # Decimal vai como número no Excel (openpyxl aceita Decimal); nada de float

    def linha(nivel, cat, grupo, material, v):
        ws.append([nivel, cat, grupo, material, num(v.orcado) if v.comparavel else None,
                   num(v.orcado_original) if v.comparavel else None, num(v.comprado), num(v.em_aprovacao),
                   num(v.comprometido), num(v.nao_previsto), num(v.sem_budget), num(v.saldo_com_pendencias),
                   num(v.pct_comprometido), v.faixa[1]])

    for cn in ui["categorias"]:
        linha("Categoria", cn.valores.rotulo, "", "", cn.valores)
        for g in cn.grupos.values():
            linha("Grupo", cn.valores.rotulo, g.nome, "", g.valores)
            for m in g.materiais.values():
                linha("Material", cn.valores.rotulo, g.nome, m.descricao, m.valores)
    linha("Total", "Total", "", "", ui["total"])
    ws2 = wb.create_sheet(painel.PERSPECTIVAS[ui["perspectiva"]][:30])
    ws2.append(["Recorte", "Budget vigente", "Comprado aprovado", "Em aprovação", "Comprometido", "Não previsto",
                "Saldo considerando pendências", "% comprometido", "Situação"])
    for v in ui["perspectivas"]:
        ws2.append([v.rotulo, num(v.orcado) if v.comparavel else None, num(v.comprado), num(v.em_aprovacao),
                    num(v.comprometido), num(v.nao_previsto), num(v.saldo_com_pendencias), num(v.pct_comprometido),
                    v.faixa[1]])
    ws3 = wb.create_sheet("Filtros")
    ws3.append(["Gerado em", timezone.localtime().strftime("%d/%m/%Y %H:%M")])
    ws3.append(["Contratos", ", ".join(c.codigo for c in ui["contratos"])])
    ws3.append(["Base / medida", f"{painel.BASES[ui['base']]} × {painel.MEDIDAS[ui['medida']]}"])
    buf = BytesIO()
    wb.save(buf)
    resp = HttpResponse(buf.getvalue(),
                        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = f'attachment; filename="gestao_custos_{timezone.localdate():%Y%m%d}.xlsx"'
    return resp
