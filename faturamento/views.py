from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from contratos.importacao import numero
from contratos.models import EmpresaFaturadora
from core import formularios
from core.permissoes import contrato_ou_404, contratos_visiveis, exigir
from dominio.calculos import RegraViolada
from faturamento import notas, painel, servicos
from faturamento.models import Lancamento, NotaFiscal, Recebimento
from medicoes.models import BM


def _mes(dados, nome, padrao):
    """Competência em qualquer formato aceito (seletores mês/ano, AAAA-MM ou MM/AAAA) — BUG-001."""
    return formularios.competencia(dados, nome, padrao)


@login_required
def previsao(request):
    exigir(request.user, "ver_previsao")
    visao = request.GET.get("visao", "faturamento")
    visao = visao if visao in ("faturamento", "recebimento") else "faturamento"
    hoje = date.today().replace(day=1)
    inicio = _mes(request.GET, "inicio", hoje)
    try:
        n = max(3, min(18, int(request.GET.get("meses", 7))))
    except ValueError:
        n = 7
    contratos = contratos_visiveis(request.user).select_related("cliente", "condicoes").exclude(status="encerrado")
    p = servicos.montar(contratos, inicio, n, visao)
    linhas = []
    for c, celulas in p.linhas_contrato:
        cel = []
        for k in p.chaves():
            itens = celulas.get(k, [])
            por_origem = {}
            for ln in itens:
                chave = ln.origem
                v = ln.faturamento if visao == "faturamento" else ln.recebimento
                if not v:
                    continue  # ex.: liberação de retenção não tem NF, só recebimento
                por_origem.setdefault(chave, [0, []])
                por_origem[chave][0] += v
                por_origem[chave][1].append(ln)
            cel.append({"total": servicos.valor(itens, visao), "partes": por_origem})
        total = sum((x["total"] for x in cel[1:-1]), 0)
        linhas.append({"c": c, "cel": cel, "total": total})
    chaves = p.chaves()
    totais = []
    for origem, rotulo in servicos.ORIGENS:
        vals = [p.totais[origem].get(k, 0) for k in chaves]
        totais.append({"origem": origem, "rotulo": rotulo, "vals": vals, "periodo": sum(vals[1:-1], 0)})
    firme = [sum(t["vals"][i] for t in totais if t["origem"] in servicos.FIRMES) for i in range(len(chaves))]
    geral = [sum(t["vals"][i] for t in totais) for i in range(len(chaves))]
    barras = []
    maximo = max(geral[1:-1] or [0]) or 1
    for i, m in enumerate(p.meses, start=1):
        partes = [(t["origem"], t["vals"][i], float(t["vals"][i]) / float(maximo) * 100) for t in totais]
        barras.append({"mes": m, "partes": partes, "total": geral[i]})
    finance_ui = painel.finance_ui(contratos, inicio, n, visao)
    if request.GET.get("formato") == "json":
        return JsonResponse(finance_ui, encoder=_JSON, json_dumps_params={"ensure_ascii": False})
    return render(request, "faturamento/previsao.html", {
        "p": p, "linhas": linhas, "totais": totais, "firme": firme, "geral": geral, "chaves": chaves,
        "visao": visao, "inicio": inicio, "n": n, "barras": barras, "origens": servicos.ORIGENS,
        "periodo_firme": sum(firme[1:-1], 0), "periodo_geral": sum(geral[1:-1], 0), "finance_ui": finance_ui})


class _JSON(DjangoJSONEncoder):
    """Decimal sai como texto ("1234.56"), para o frontend não perder centavos em ponto flutuante."""


@login_required
@require_POST
def lancar(request, contrato_pk):
    """Projeção (Lancamento) ou NF digitada (NotaFiscal, D29)."""
    contrato = contrato_ou_404(request.user, contrato_pk)
    exigir(request.user, "lancar_faturamento")
    volta = f"/contratos/{contrato.pk}/?aba=faturamento"
    try:
        tipo = request.POST.get("tipo", "projecao")
        competencia = _mes(request.POST, "competencia", None)
        if competencia is None:
            raise ValueError("Informe a competência (mês e ano).")
        valor = numero(request.POST.get("valor_nf", "0"))
        if valor < 0:
            raise ValueError("Valor não pode ser negativo.")
        data_nf = date.fromisoformat(request.POST["data_nf"]) if request.POST.get("data_nf") else None
        descricao = request.POST.get("descricao", "").strip()[:200]
        if tipo == "projecao":
            Lancamento.objects.create(
                contrato=contrato, tipo=Lancamento.Tipo.PROJECAO, competencia=competencia,
                descricao=descricao or "Projeção", valor_nf=valor,
                descontos=numero(request.POST.get("descontos", "0")),
                obs_descontos=request.POST.get("obs_descontos", "").strip()[:200])
        elif tipo in ("faturado", "adiantamento"):
            empresa = EmpresaFaturadora.objects.filter(pk=request.POST.get("empresa") or 0,
                                                       organizacao=contrato.organizacao).first()
            bm = None
            if request.POST.get("bm"):
                bm = BM.objects.filter(pk=request.POST["bm"], contrato=contrato).first()
                if bm is None:
                    raise Http404()
            notas.emitir_nf(
                contrato, request.user, empresa=empresa, valor=valor, competencia=competencia,
                numero=request.POST.get("numero_nf", ""), serie=request.POST.get("serie", ""), data_emissao=data_nf,
                descontos=numero(request.POST.get("descontos", "0")),
                obs_descontos=request.POST.get("obs_descontos", ""),
                descricao=descricao or (f"NF do {bm.rotulo}" if bm else ""),
                alocacoes=[(bm, valor)] if bm else None,
                tipo=NotaFiscal.Tipo.ADIANTAMENTO if tipo == "adiantamento" else None)
        else:
            raise ValueError("Tipo inválido.")
    except (ValueError, TypeError, RegraViolada) as e:
        messages.error(request, str(e) or "Confira os valores.")
        return redirect(volta)
    messages.success(request, "NF registrada." if tipo != "projecao" else "Projeção registrada.")
    return redirect(volta)


@login_required
@require_POST
def cancelar_nf(request, pk):
    nf = NotaFiscal.objects.filter(pk=pk).first()
    if nf is None:
        raise Http404()
    contrato = contrato_ou_404(request.user, nf.contrato_id)
    try:
        notas.cancelar_nf(nf, request.user, request.POST.get("motivo", ""))
        messages.success(request, "NF cancelada. O saldo do BM voltou para a previsão.")
    except RegraViolada as e:
        messages.error(request, str(e))
    return redirect(f"/contratos/{contrato.pk}/?aba=faturamento")


@login_required
@require_POST
def excluir(request, pk):
    lanc = Lancamento.objects.filter(pk=pk).select_related("contrato").first()
    if lanc is None:
        raise Http404()
    contrato = contrato_ou_404(request.user, lanc.contrato_id)
    exigir(request.user, "lancar_faturamento")
    if lanc.tipo != Lancamento.Tipo.PROJECAO:
        messages.error(request, "Lançamento histórico de NF não se apaga; cancele a NF.")
    else:
        lanc.delete()
        messages.success(request, "Projeção removida.")
    return redirect(f"/contratos/{contrato.pk}/?aba=faturamento")


@login_required
@require_POST
def receber(request, pk):
    """Recebimento efetivo (D35): valor vazio = saldo inteiro da NF."""
    nf = NotaFiscal.objects.filter(pk=pk).first()
    if nf is None:
        raise Http404()
    contrato = contrato_ou_404(request.user, nf.contrato_id)
    try:
        texto = request.POST.get("valor", "").strip()
        valor = numero(texto) if texto else nf.saldo_a_receber
        data = date.fromisoformat(request.POST["data"]) if request.POST.get("data") else None
        notas.registrar_recebimento(nf, request.user, data=data, valor=valor,
                                    observacao=request.POST.get("observacao", ""))
        messages.success(request, "Recebimento registrado.")
    except (RegraViolada, ValueError) as e:
        messages.error(request, str(e) or "Confira data e valor.")
    return redirect(request.POST.get("volta") or f"/contratos/{contrato.pk}/?aba=faturamento")


@login_required
@require_POST
def estornar_recebimento(request, pk):
    r = Recebimento.objects.select_related("nf").filter(pk=pk).first()
    if r is None:
        raise Http404()
    contrato = contrato_ou_404(request.user, r.nf.contrato_id)
    try:
        notas.estornar_recebimento(r, request.user, request.POST.get("motivo", ""))
        messages.success(request, "Recebimento estornado: o valor voltou a receber.")
    except RegraViolada as e:
        messages.error(request, str(e))
    return redirect(f"/contratos/{contrato.pk}/?aba=faturamento")


@login_required
def pendencias(request):
    """BMs aprovados por etapa do faturamento e NFs a receber (item 5.3)."""
    exigir(request.user, "ver_previsao")
    contratos = contratos_visiveis(request.user).exclude(status="encerrado")
    grupos, nfs = notas.pendencias(contratos)
    hoje = timezone.localdate()
    for nf in nfs:
        nf.vencimento = nf.data_recebimento or servicos.data_recebimento(nf.contrato, nf.competencia, nf.data_emissao)
    return render(request, "faturamento/pendencias.html", {
        "etapas": [(chave, rotulo, grupos[chave]) for chave, rotulo in notas.ETAPAS],
        "nfs": nfs, "hoje": hoje,
        "total_a_faturar": sum((p.saldo for k in ("aguardando_liberacao", "aguardando_nf", "parcial")
                                for p in grupos[k]), 0),
        "total_a_receber": sum((nf.saldo_a_receber for nf in nfs), 0)})
