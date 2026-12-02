from datetime import date
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from contratos.importacao import numero
from core import formularios
from core.permissoes import contrato_ou_404, contratos_visiveis, pode
from dominio.calculos import RegraViolada
import json

from medicoes import eventograma, exportacao, planilha_campo, servicos
from medicoes.models import BM


def _bm_ou_404(usuario, pk):
    bm = BM.objects.select_related("contrato", "contrato__cliente").filter(
        pk=pk, contrato__in=contratos_visiveis(usuario)).first()
    if bm is None:
        raise Http404("BM não encontrado.")
    return bm


@login_required
def lista(request):
    status = request.GET.get("status", "")
    qs = BM.objects.filter(contrato__in=contratos_visiveis(request.user)).select_related("contrato", "contrato__cliente")
    if status:
        qs = qs.filter(status=status)
    return render(request, "medicoes/lista.html", {
        "bms": qs.order_by("-competencia", "contrato__codigo", "-numero", "-revisao"), "status": status,
        "status_opcoes": BM.Status.choices})


@login_required
@require_POST
def novo(request, contrato_pk):
    contrato = contrato_ou_404(request.user, contrato_pk)
    competencia = formularios.competencia(request.POST)
    if competencia is None:
        messages.error(request, "Informe a competência da medição (mês e ano).")
        return redirect(f"/contratos/{contrato.pk}/?aba=bm")
    try:
        bm = servicos.criar_bm(contrato, competencia, request.user)
    except RegraViolada as e:
        messages.error(request, str(e))
        request.session["form_competencia_bm"] = {"mes": competencia.month, "ano": competencia.year}
        return redirect(f"/contratos/{contrato.pk}/?aba=bm")
    messages.success(request, f"{bm.rotulo} criado em rascunho.")
    return redirect("bm", pk=bm.pk)


def _modo(request):
    modo = request.POST.get("modo") or request.GET.get("modo") or request.session.get("bm_modo") or "acumulado"
    modo = modo if modo in ("acumulado", "periodo") else "acumulado"
    request.session["bm_modo"] = modo
    return modo


def _saldos_nf(bm):
    from faturamento import notas
    return notas.saldos_do_bm(bm)


def _nfs_do_bm(bm):
    return bm.alocacoes_nf.select_related("nf", "nf__empresa").order_by("nf__competencia", "nf_id")


def _faturamento_do_bm(bm):
    """Saldo a faturar, previsão de recebimento e revisões, para o painel do BM (itens 5 e 6)."""
    from faturamento import servicos as fat
    saldos = _saldos_nf(bm)
    mes_nf = (bm.data_prevista_faturamento or bm.competencia).replace(day=1)
    prazo, dias = fat._prazo(bm.contrato)
    revisoes = list(BM.objects.filter(contrato=bm.contrato, numero=bm.numero).order_by("revisao"))
    motivo_anterior = ""
    for r in revisoes:  # o motivo de cada revisão é o que fechou a anterior (devolução ou reabertura)
        r.motivo_revisao = motivo_anterior if r.revisao else ""
        fechou = r.eventos.filter(para_status__in=("devolvido", "estornado")).order_by("-quando").first()
        motivo_anterior = fechou.comentario if fechou else ""
    return {"saldo_nf_total": sum((x.saldo for x in saldos), 0), "revisoes": revisoes,
            "recebimento_previsto": fat.data_recebimento(bm.contrato, mes_nf, bm.data_prevista_faturamento),
            "condicao_pagamento": f"{prazo} dias" + (f", pagamento às {', '.join(map(str, dias))}" if dias else "")}


def _contexto(request, bm, erros=None, valores=None, obs=None):
    blocos = servicos.blocos_do_contrato(bm.contrato)
    fechamento = servicos.fechamento_blocos(bm) if bm.medicao_aprovada is not None else \
        servicos.fechamento_blocos(bm, usar_aceito=False)
    principal = servicos.bloco_principal(blocos)
    config = {
        "blocos": [{"id": b.pk, "nome": b.nome, "direto": b.direto, "ret": str(b.pct_retencao),
                    "am": str(b.pct_amortizacao), "fonte": servicos.fonte_adiantamento(b, blocos).pk,
                    "empresa": (b.empresa.nome if b.empresa and not b.direto else
                                (principal.empresa.nome if principal and principal.empresa else ""))}
                   for b in blocos],
        "saldos": {str(b.pk): str(servicos.saldo_a_amortizar(bm, b, blocos)) for b in blocos},
        "principal": principal.pk if principal else None,
        "principal_empresa": principal.empresa.nome if principal and principal.empresa else "",
        "dd": str(bm.desconto_direto),
    }
    return {
        "bm": bm, "c": bm.contrato, "grupos": servicos.grade(bm), "totais": servicos.totais(bm),
        "resumo": servicos.resumo_financeiro(bm), "eventos": bm.eventos.select_related("usuario"),
        "erros": erros or {}, "valores": valores or {}, "obs": obs or {}, "modo": _modo(request),
        "pode_editar": bm.editavel and pode(request.user, "elaborar_bm"),
        "revisoes": bm.contrato.bms.filter(numero=bm.numero).exclude(pk=bm.pk).order_by("revisao"),
        "fechamento": fechamento, "receber": servicos.a_receber_por_empresa(bm, fechamento),
        "saldos_nf": _saldos_nf(bm), "nfs_do_bm": _nfs_do_bm(bm), **_faturamento_do_bm(bm),
        "tem_direto": any(b.direto for b in blocos), "config": config,
    }


@login_required
def detalhe(request, pk):
    bm = _bm_ou_404(request.user, pk)
    return render(request, "medicoes/detalhe.html", _contexto(request, bm))


def _gravar(request, bm, medidas, obs, modo, desconto_direto=None, origem="tela"):
    try:
        servicos.salvar_avanco(bm, medidas, request.user, versao=request.POST.get("versao"),
                               desconto_direto=desconto_direto, modo=modo, observacoes=obs)
    except servicos.ErrosDeMedicao as e:
        messages.error(request, f"{e} Nada foi salvo; corrija os itens em destaque.")
        valores = {k: (str(v) if v is not None else "") for k, v in medidas.items()}
        return render(request, "medicoes/detalhe.html", _contexto(request, bm, e.erros, valores, obs), status=400)
    except RegraViolada as e:
        messages.error(request, str(e))
        return redirect("bm", pk=bm.pk)
    messages.success(request, "Avanço salvo." if origem == "tela" else
                     f"Planilha de campo aplicada: {len(medidas)} itens lidos.")
    return redirect("bm", pk=bm.pk)


@login_required
@require_POST
def salvar(request, pk):
    bm = _bm_ou_404(request.user, pk)
    modo = _modo(request)
    brutos = {int(k[2:]): v for k, v in request.POST.items() if k.startswith("m_")}
    obs = {int(k[2:]): v for k, v in request.POST.items() if k.startswith("o_")}
    medidas, invalidos = {}, {}
    for item_id, v in brutos.items():
        try:
            medidas[item_id] = numero(v) if str(v).strip() != "" else ("" if modo == "acumulado" else Decimal("0"))
        except ValueError:
            invalidos[item_id] = "Número inválido. Use vírgula para decimais, ex.: 12,5."
    try:
        dd = numero(request.POST.get("desconto_direto", "0"))
    except ValueError:
        invalidos[0] = "Desconto direto inválido."
        dd = None
    if invalidos:
        messages.error(request, "Há número inválido; corrija os itens em destaque.")
        return render(request, "medicoes/detalhe.html", _contexto(request, bm, invalidos, brutos, obs), status=400)
    return _gravar(request, bm, medidas, obs, modo, dd)


@login_required
def planilha(request, pk):
    """GET baixa a planilha de campo; POST aplica a planilha preenchida."""
    bm = _bm_ou_404(request.user, pk)
    if request.method == "POST":
        arquivo = request.FILES.get("arquivo")
        if not arquivo:
            messages.error(request, "Escolha o arquivo da planilha de campo.")
            return redirect("bm", pk=pk)
        try:
            medidas, obs = planilha_campo.ler(arquivo)
        except Exception as e:
            messages.error(request, f"Não foi possível ler a planilha: {e}")
            return redirect("bm", pk=pk)
        request.session["bm_modo"] = "acumulado"
        return _gravar(request, bm, medidas, obs, "acumulado", origem="planilha")
    nome = f"{bm.contrato.codigo}_BM{bm.numero:02d}_planilha_de_campo.xlsx".replace("/", "-")
    resposta = HttpResponse(planilha_campo.gerar(bm),
                            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resposta["Content-Disposition"] = f'attachment; filename="{nome}"'
    return resposta


@login_required
@require_POST
def acao(request, pk):
    bm = _bm_ou_404(request.user, pk)
    nome = request.POST.get("acao", "")
    aceitos = None
    if nome == "aprovar":
        aceitos = {}
        try:
            for chave, valor in request.POST.items():
                if chave.startswith("a_") and valor.strip() != "":
                    aceitos[int(chave[2:])] = numero(valor)
        except ValueError:
            messages.error(request, "Valor aceito inválido.")
            return redirect("bm", pk=pk)
    emitidas = []
    try:
        with transaction.atomic():  # liberar + NFs: tudo ou nada
            bm, nova = servicos.transicionar(bm, nome, request.user, request.POST.get("comentario", ""), aceitos)
            if nome == "liberar":
                emitidas = _nfs_da_liberacao(request, bm)
    except RegraViolada as e:
        messages.error(request, str(e))
        return redirect("bm", pk=pk)
    except (ValueError, ArithmeticError):
        messages.error(request, "Confira os dados da NF (valor e data).")
        return redirect("bm", pk=pk)
    if emitidas:
        messages.success(request, f"{bm.rotulo} liberado com {len(emitidas)} NF(s) registrada(s).")
        return redirect("bm", pk=pk)
    if nova:
        messages.success(request, f"{bm.rotulo} {bm.get_status_display().lower()}. Aberta a {nova.rotulo} em rascunho.")
        return redirect("bm", pk=nova.pk)
    messages.success(request, f"{bm.rotulo}: {bm.get_status_display().lower()}.")
    return redirect("bm", pk=pk)


@login_required
def exportar_xlsx(request, pk):
    bm = _bm_ou_404(request.user, pk)
    conteudo = exportacao.xlsx_padrao(bm)
    nome = f"{bm.contrato.codigo}_BM{bm.numero:02d}{'r' + str(bm.revisao) if bm.revisao else ''}_{bm.competencia:%Y-%m}.xlsx"
    resposta = HttpResponse(conteudo, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resposta["Content-Disposition"] = f'attachment; filename="{nome.replace("/", "-")}"'
    return resposta


@login_required
def imprimir(request, pk):
    bm = _bm_ou_404(request.user, pk)
    return render(request, "medicoes/imprimir.html", {"ev": eventograma.montar(bm), "bm": bm, "c": bm.contrato})


@login_required
def logo(request, empresa_pk):
    from contratos.models import EmpresaFaturadora
    from core.permissoes import organizacao
    empresa = EmpresaFaturadora.objects.filter(pk=empresa_pk, organizacao=organizacao(request.user)).first()
    if not empresa or not empresa.logo:
        raise Http404()
    return HttpResponse(bytes(empresa.logo), content_type=empresa.logo_tipo or "image/png")


def _nfs_da_liberacao(request, bm):
    """NF digitada junto com a liberação (D29): uma por empresa; linha vazia = lançar depois."""
    from datetime import date

    from faturamento import notas
    criadas = []
    for saldo in notas.saldos_do_bm(bm):
        prefixo = f"nf{saldo.bloco.pk}_"
        numero_nf = request.POST.get(prefixo + "numero", "").strip()
        texto_valor = request.POST.get(prefixo + "valor", "").strip()
        if not numero_nf and not texto_valor:
            continue
        valor = numero(texto_valor) if texto_valor else saldo.saldo
        data_texto = request.POST.get(prefixo + "data", "").strip()
        data_nf = date.fromisoformat(data_texto) if data_texto else None
        criadas.append(notas.emitir_nf(
            bm.contrato, request.user, empresa=saldo.empresa, valor=valor, numero=numero_nf,
            competencia=(data_nf or bm.competencia).replace(day=1), data_emissao=data_nf,
            descontos=numero(request.POST.get(prefixo + "descontos", "") or "0"),
            obs_descontos=request.POST.get(prefixo + "obs", ""), descricao=f"NF do {bm.rotulo}",
            alocacoes=[(bm, valor)]))
    return criadas


@login_required
@require_POST
def registrar_nf(request, pk):
    """NF de um BM já liberado, com os dados do BM pré-preenchidos (item 5.3)."""
    bm = _bm_ou_404(request.user, pk)
    if bm.status != BM.Status.LIBERADO:
        messages.error(request, "Só BM liberado para faturamento recebe NF.")
        return redirect("bm", pk=pk)
    try:
        with transaction.atomic():
            criadas = _nfs_da_liberacao(request, bm)
        if not criadas:
            raise RegraViolada("Preencha o nº ou o valor da NF de pelo menos uma empresa.")
    except RegraViolada as e:
        messages.error(request, str(e))
        return redirect(f"/bms/{pk}/#nf")
    except (ValueError, ArithmeticError):
        messages.error(request, "Confira os dados da NF (valor e data).")
        return redirect(f"/bms/{pk}/#nf")
    messages.success(request, f"{len(criadas)} NF(s) registrada(s) no {bm.rotulo}.")
    return redirect("bm", pk=pk)


@login_required
@require_POST
def datas(request, pk):
    from faturamento import notas
    bm = _bm_ou_404(request.user, pk)
    texto = request.POST.get("data_prevista_faturamento", "").strip()
    try:
        notas.definir_data_prevista(bm, request.user, date.fromisoformat(texto) if texto else None)
        messages.success(request, "Data prevista da NF atualizada na previsão.")
    except (RegraViolada, ValueError) as e:
        messages.error(request, str(e) or "Data inválida.")
    return redirect("bm", pk=pk)
