"""Painel executivo de faturamento e Realizado × Projetado (D32–D34).

Tudo o que o frontend mostra é calculado aqui, em Decimal, a partir das mesmas linhas da previsão
(faturamento/servicos.linhas_do_contrato): nada é contado duas vezes e o template só exibe.
Contrato de dados com o frontend: docs/CONTRATO_DADOS_FRONTEND.md.

Base única: valor da NF própria (a NF do BM sai líquida de amortização e retenção; NF de adiantamento conta
como faturado). Percentuais vêm de 0 a 100 (ou None quando não há base).
"""
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from contratos.indicadores import indicadores
from contratos.models import Contrato
from core.permissoes import exigir
from dominio import calculos as calc
from dominio.calculos import RegraViolada
from faturamento.models import NotaFiscal, PrevisaoVersao, PrevisaoVersaoLinha, Recebimento
from faturamento.servicos import linhas_do_contrato, mes, montar, somar_meses

ZERO = Decimal("0")
PROGRAMADAS = ("bm_aprovado", "bm_em_aprovacao", "projecao", "projecao_a_reprogramar")
MESES = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]


def mes_atual():
    return timezone.localdate().replace(day=1)


def rotulo_mes(m: date) -> str:
    return f"{MESES[m.month - 1]}/{m:%y}"


@dataclass
class Financeiro:
    """Indicadores acumulados (independentes do período) de um contrato ou da carteira."""
    valor_original: Decimal = ZERO
    aditivos: Decimal = ZERO
    vigente: Decimal = ZERO
    faturamento_direto: Decimal = ZERO
    vigente_proprio: Decimal = ZERO
    faturado: Decimal = ZERO
    pct_faturado: Decimal | None = None
    saldo_a_faturar: Decimal = ZERO
    medido: Decimal = ZERO
    pct_medido: Decimal | None = None
    residual_a_medir: Decimal = ZERO
    bm_aprovado_nao_faturado: Decimal = ZERO
    bm_em_aprovacao: Decimal = ZERO
    projecao_futura: Decimal = ZERO
    projecao_vencida: Decimal = ZERO
    programado: Decimal = ZERO
    sem_programacao: Decimal = ZERO
    pct_cobertura: Decimal | None = None
    status_cobertura: str = "sem_saldo"
    adiantamento_a_amortizar: Decimal = ZERO
    retencoes_a_liberar: Decimal = ZERO
    a_receber_estimado: Decimal = ZERO
    recebido: Decimal = ZERO
    saldo_a_receber: Decimal = ZERO
    a_receber_vencido: Decimal = ZERO
    proximo_faturamento_mes: date | None = None
    proximo_faturamento_valor: Decimal = ZERO
    encerramento_previsto: date | None = None
    fd_origem: str = "eap"  # eap | informado

    def fechar(self):
        """Recalcula os derivados a partir das somas (carteira: nunca média de percentuais)."""
        self.pct_faturado = calc.percentual(self.faturado, self.vigente_proprio)
        self.pct_medido = calc.percentual(self.medido, self.vigente)
        self.programado = calc.dinheiro(self.bm_aprovado_nao_faturado + self.bm_em_aprovacao + self.projecao_futura)
        self.sem_programacao, self.pct_cobertura, self.status_cobertura = calc.cobertura(
            self.saldo_a_faturar, self.programado)
        return self


SOMAVEIS = [f for f in Financeiro.__dataclass_fields__ if f not in (
    "pct_faturado", "pct_medido", "pct_cobertura", "status_cobertura", "programado", "sem_programacao",
    "proximo_faturamento_mes", "proximo_faturamento_valor", "encerramento_previsto", "fd_origem")]


def _fd_realizado(contrato) -> Decimal:
    from medicoes.models import BM, BMBloco
    aprovados = contrato.bms.filter(status__in=BM.APROVADOS)
    desconto = aprovados.aggregate(t=Sum("desconto_direto"))["t"] or ZERO
    blocos = (BMBloco.objects.filter(bm__in=aprovados, bloco__tipo="direto").aggregate(t=Sum("medicao"))["t"]
              or ZERO)
    return desconto + blocos


def financeiro_do_contrato(contrato, hoje: date | None = None, linhas=None) -> Financeiro:
    hoje = hoje or mes_atual()
    ind = indicadores(contrato)
    linhas = linhas if linhas is not None else linhas_do_contrato(contrato)
    f = Financeiro(vigente=ind.vigente, medido=ind.medido, residual_a_medir=ind.residual_a_medir)

    primeira = contrato.revisoes.exclude(aprovada_em=None).order_by("numero").first()
    vigente_rev = contrato.revisao_vigente()
    f.valor_original = ind.vigente if (primeira is None or primeira == vigente_rev) else primeira.valor_total
    f.aditivos = calc.dinheiro(f.vigente - f.valor_original)

    if contrato.fd_saldo_a_realizar is not None:
        f.faturamento_direto, f.fd_origem = calc.dinheiro(_fd_realizado(contrato) + contrato.fd_saldo_a_realizar), \
            "informado"
    else:
        f.faturamento_direto = ind.vigente_direto
    f.vigente_proprio = calc.dinheiro(f.vigente - f.faturamento_direto)

    f.faturado = calc.dinheiro(sum((l.faturamento for l in linhas if l.origem == "faturado"), ZERO))
    f.saldo_a_faturar = calc.dinheiro(f.vigente_proprio - f.faturado)
    f.bm_aprovado_nao_faturado = calc.dinheiro(sum((l.faturamento for l in linhas if l.origem == "bm_aprovado"), ZERO))
    f.bm_em_aprovacao = calc.dinheiro(sum((l.faturamento for l in linhas if l.origem == "bm_em_aprovacao"), ZERO))
    projecoes = [l for l in linhas if l.origem in ("projecao", "projecao_a_reprogramar")]
    f.projecao_futura = calc.dinheiro(sum((l.faturamento for l in projecoes if l.competencia >= hoje), ZERO))
    f.projecao_vencida = calc.dinheiro(sum((l.faturamento for l in projecoes if l.competencia < hoje), ZERO))
    f.adiantamento_a_amortizar = calc.dinheiro(ind.adiantamento - ind.amortizado)
    f.retencoes_a_liberar = ind.retido
    dia = timezone.localdate()
    abertas = [l for l in linhas if l.origem == "faturado"]  # recebimento = saldo ainda não recebido da NF
    f.recebido = calc.dinheiro(sum((l.recebimento for l in linhas if l.origem == "recebido"), ZERO))
    f.saldo_a_receber = calc.dinheiro(sum((l.recebimento for l in abertas), ZERO))
    f.a_receber_vencido = calc.dinheiro(sum((l.recebimento for l in abertas
                                             if l.data_recebimento and l.data_recebimento < dia), ZERO))
    f.a_receber_estimado = calc.dinheiro(f.saldo_a_receber - f.a_receber_vencido)

    por_mes = defaultdict(lambda: ZERO)
    for l in linhas:
        projecao = l.origem in ("projecao", "projecao_a_reprogramar")
        if l.origem in PROGRAMADAS and l.soma and (not projecao or l.competencia >= hoje):
            por_mes[max(l.competencia, hoje)] += l.faturamento
    if por_mes:
        f.proximo_faturamento_mes = min(por_mes)
        f.proximo_faturamento_valor = calc.dinheiro(por_mes[f.proximo_faturamento_mes])
    f.encerramento_previsto = contrato.data_fim or (max(por_mes) if por_mes else None)
    return f.fechar()


def somar(financeiros) -> Financeiro:
    total = Financeiro()
    for f in financeiros:
        for campo in SOMAVEIS:
            setattr(total, campo, getattr(total, campo) + getattr(f, campo))
    proximos = [f.proximo_faturamento_mes for f in financeiros if f.proximo_faturamento_mes]
    if proximos:
        total.proximo_faturamento_mes = min(proximos)
        total.proximo_faturamento_valor = sum((f.proximo_faturamento_valor for f in financeiros
                                               if f.proximo_faturamento_mes == total.proximo_faturamento_mes), ZERO)
    return total.fechar()


# --- Versões congeladas (baseline e revisões) -------------------------------------------------------------

def _gravar_linhas(versao, contratos):
    agregado = defaultdict(lambda: [ZERO, ZERO])
    for c in contratos:
        for ln in linhas_do_contrato(c):
            if ln.soma:
                k = (c.pk, ln.origem, ln.competencia, mes(ln.data_recebimento))
                agregado[k][0] += ln.faturamento
                agregado[k][1] += ln.recebimento
    PrevisaoVersaoLinha.objects.bulk_create([
        PrevisaoVersaoLinha(versao=versao, contrato_id=c, origem=o, competencia=m, mes_recebimento=mr,
                            faturamento=calc.dinheiro(v[0]), recebimento=calc.dinheiro(v[1]))
        for (c, o, m, mr), v in agregado.items()])
    return len(agregado)


@transaction.atomic
def congelar(organizacao, nome: str, usuario, motivo: str = "", baseline: bool = False) -> PrevisaoVersao:
    """Grava a previsão atual de todos os contratos não encerrados da organização. Imutável depois."""
    exigir(usuario, "lancar_faturamento")
    nome = (nome or "").strip()[:60]
    if not nome:
        raise RegraViolada("Dê um nome à versão (ex.: R03).")
    carteira = PrevisaoVersao.objects.filter(organizacao=organizacao, contrato=None)
    if carteira.filter(nome=nome).exists():
        raise RegraViolada(f"Já existe a versão {nome}.")
    if baseline and carteira.filter(baseline=True).exists():
        raise RegraViolada("Já existe uma baseline. Congele esta como revisão.")
    versao = PrevisaoVersao.objects.create(organizacao=organizacao, nome=nome, baseline=baseline,
                                           motivo=(motivo or "")[:300], criada_por=usuario)
    _gravar_linhas(versao, Contrato.objects.filter(organizacao=organizacao).exclude(status="encerrado"))
    return versao


@transaction.atomic
def congelar_baseline(contrato, usuario, motivo: str = "") -> PrevisaoVersao:
    """Baseline do contrato (D42): B0 na primeira vez; B1, B2… quando refeita, sempre com motivo.
    A nova baseline vale a partir do mês seguinte; os meses anteriores continuam com a que estava em vigor."""
    exigir(usuario, "congelar_baseline")
    contrato = Contrato.objects.select_for_update().get(pk=contrato.pk)
    anteriores = PrevisaoVersao.objects.filter(contrato=contrato, baseline=True).count()
    motivo = (motivo or "").strip()[:300]
    if anteriores and not motivo:
        raise RegraViolada("Informe o motivo para refazer a baseline (ex.: aditivo, mudança de cronograma).")
    versao = PrevisaoVersao.objects.create(organizacao_id=contrato.organizacao_id, contrato=contrato,
                                           nome=f"B{anteriores}", baseline=True, criada_por=usuario,
                                           motivo=motivo or "Baseline inicial do contrato")
    if not _gravar_linhas(versao, [contrato]):
        raise RegraViolada("Não há faturamento programado para congelar. Preencha o planejamento antes.")
    return versao


def _serie(versao, contrato_ids, visao):
    """{(contrato_id, mês): valor} de uma versão congelada."""
    campo_mes = "competencia" if visao == "faturamento" else "mes_recebimento"
    campo_valor = "faturamento" if visao == "faturamento" else "recebimento"
    linhas = (versao.linhas.filter(contrato_id__in=contrato_ids).values("contrato_id", campo_mes)
              .annotate(t=Sum(campo_valor)))
    return {(l["contrato_id"], l[campo_mes]): l["t"] for l in linhas}


def _versao_no_inicio(versoes, m: date):
    """Versão vigente no início do mês: a última congelada antes do dia 1; sem nenhuma, a baseline."""
    inicio = timezone.make_aware(datetime.combine(m, time.min))
    anteriores = [v for v in versoes if v.criada_em < inicio]
    return anteriores[-1] if anteriores else next((v for v in versoes if v.baseline), None)


@dataclass
class MesDesempenho:
    mes: date
    label: str
    estado: str  # encerrado | em_andamento | futuro  (sem fechamento mensal ainda: passado = encerrado)
    baseline: Decimal
    forecast: Decimal
    projetado: Decimal
    projetado_versao: str
    realizado: Decimal | None
    desvio: Decimal | None
    desvio_pct: Decimal | None
    atingimento: Decimal | None
    atingimento_parcial: Decimal | None
    desvio_baseline: Decimal | None
    baseline_acum: Decimal = ZERO
    forecast_acum: Decimal = ZERO
    realizado_acum: Decimal | None = None


@dataclass
class Desempenho:
    meses: list = field(default_factory=list)
    baseline: str | None = None
    por_contrato: list = field(default_factory=list)
    por_cliente: list = field(default_factory=list)


def _versoes(contratos):
    """Versões da carteira e baselines de cada contrato, em ordem de criação."""
    carteira = list(PrevisaoVersao.objects.filter(organizacao=contratos[0].organizacao_id, contrato=None)
                    .order_by("criada_em", "id"))
    por_contrato = defaultdict(list)
    for v in (PrevisaoVersao.objects.filter(contrato__in=[c.pk for c in contratos], baseline=True)
              .order_by("criada_em", "id")):
        por_contrato[v.contrato_id].append(v)
    return carteira, por_contrato


def desempenho(contratos, meses: list, visao: str = "faturamento", hoje: date | None = None) -> Desempenho:
    """Baseline = baseline do contrato em vigor no início do mês (sem baseline própria: a da carteira).
    Projetado = versão mais recente congelada antes do mês, da carteira ou do próprio contrato."""
    hoje = hoje or mes_atual()
    contratos = list(contratos)
    if not contratos or not meses:
        return Desempenho()
    carteira, bases_c = _versoes(contratos)
    base_cart = next((v for v in carteira if v.baseline), None)
    if base_cart is None and not bases_c:
        return Desempenho()
    ids = [c.pk for c in contratos]
    series = {v.pk: _serie(v, ids, visao) for v in carteira + [v for lst in bases_c.values() for v in lst]}
    # empate na data (baseline copiada da carteira, D42): a da carteira prevalece, com os mesmos números
    candidatas = {i: sorted(carteira + bases_c.get(i, []), key=lambda v: (v.criada_em, v.contrato_id is None))
                  for i in ids}

    def base_de(i, m):
        return _versao_no_inicio(bases_c[i], m) if bases_c.get(i) else base_cart

    def proj_de(i, m):
        return _versao_no_inicio(candidatas[i], m) if candidatas[i] else None

    def val(v, i, m):
        return series[v.pk].get((i, m), ZERO) if v else ZERO

    def rotulo_projetado(m):
        vig = _versao_no_inicio(carteira, m) if carteira else None
        proprias = {proj_de(i, m) for i in ids} - {None} - set(carteira)
        if vig is None:
            nomes = {v.nome for v in proprias}
            return nomes.pop() if len(nomes) == 1 else "baselines dos contratos"
        if any(v.criada_em > vig.criada_em for v in proprias):
            return f"{vig.nome} + baselines refeitas"
        return vig.nome

    def rotulo_baseline():
        refeitas = [v for lst in bases_c.values() for v in lst if not base_cart or v.criada_em > base_cart.criada_em]
        if base_cart and not refeitas:
            return base_cart.nome
        if len(ids) == 1 and bases_c.get(ids[0]):
            return bases_c[ids[0]][-1].nome
        return "baselines dos contratos"

    prev = montar(contratos, meses[0], len(meses), visao)
    forecast_c = defaultdict(lambda: ZERO)  # (contrato, mês) -> valor
    for c, celulas in prev.linhas_contrato:
        for m in meses:
            forecast_c[(c.pk, m)] = sum((l.faturamento if visao == "faturamento" else l.recebimento
                                         for l in celulas.get(m, []) if l.soma), ZERO)
    realizado_c = defaultdict(lambda: ZERO)
    if visao == "faturamento":
        for nf in (NotaFiscal.objects.filter(contrato_id__in=ids, status=NotaFiscal.Status.EMITIDA,
                                             competencia__gte=meses[0], competencia__lte=meses[-1])
                   .values("contrato_id", "competencia").annotate(t=Sum("valor"))):
            realizado_c[(nf["contrato_id"], nf["competencia"].replace(day=1))] += nf["t"]
    else:  # recebimento realizado: baixas registradas (D35), pelo mês da data de recebimento
        for r in (Recebimento.objects.filter(nf__contrato_id__in=ids, status=Recebimento.Status.VALIDO,
                                             data__gte=meses[0], data__lt=somar_meses(meses[-1], 1))
                  .values("nf__contrato_id", "data", "valor")):
            realizado_c[(r["nf__contrato_id"], r["data"].replace(day=1))] += r["valor"]

    saida = Desempenho(baseline=rotulo_baseline())
    acum_b = acum_f = acum_r = ZERO
    por_contrato = defaultdict(lambda: {"projetado": ZERO, "realizado": ZERO, "baseline": ZERO})
    for m in meses:
        estado = "futuro" if m > hoje else "em_andamento" if m == hoje else "encerrado"
        b = calc.dinheiro(sum((val(base_de(i, m), i, m) for i in ids), ZERO))
        p = calc.dinheiro(sum((val(proj_de(i, m), i, m) for i in ids), ZERO))
        fc = calc.dinheiro(sum((forecast_c[(i, m)] for i in ids), ZERO))
        r = calc.dinheiro(sum((realizado_c[(i, m)] for i in ids), ZERO))
        desvio = desvio_pct = ating = ating_parcial = desvio_b = None
        if r is not None and estado == "encerrado":
            desvio, desvio_pct, ating = calc.desempenho(p, r)
            desvio_b = calc.dinheiro(r - b)
            for i in ids:
                por_contrato[i]["projetado"] += val(proj_de(i, m), i, m)
                por_contrato[i]["baseline"] += val(base_de(i, m), i, m)
                por_contrato[i]["realizado"] += realizado_c[(i, m)]
        elif r is not None and estado == "em_andamento":
            ating_parcial = calc.percentual(r, p)
        acum_b += b
        acum_f += fc
        if r is not None and estado != "futuro":
            acum_r += r
        saida.meses.append(MesDesempenho(
            m, rotulo_mes(m), estado, b, fc, p, rotulo_projetado(m), r if estado != "futuro" else None, desvio,
            desvio_pct, ating, ating_parcial, desvio_b, calc.dinheiro(acum_b), calc.dinheiro(acum_f),
            calc.dinheiro(acum_r) if (r is not None and estado != "futuro") else None))

    nomes = {c.pk: c for c in contratos}
    clientes = defaultdict(lambda: {"projetado": ZERO, "realizado": ZERO, "baseline": ZERO})
    for i, v in por_contrato.items():
        c = nomes[i]
        desvio, desvio_pct, ating = calc.desempenho(v["projetado"], v["realizado"])
        saida.por_contrato.append({"contrato_id": i, "codigo": c.codigo, "cliente": c.cliente.razao_social,
                                   "baseline": calc.dinheiro(v["baseline"]), "projetado": calc.dinheiro(v["projetado"]),
                                   "realizado": calc.dinheiro(v["realizado"]), "desvio": desvio,
                                   "desvio_pct": desvio_pct, "atingimento": ating})
        for k in ("projetado", "realizado", "baseline"):
            clientes[c.cliente.razao_social][k] += v[k]
    saida.por_contrato.sort(key=lambda x: abs(x["desvio"]), reverse=True)
    for nome, v in clientes.items():
        desvio, desvio_pct, ating = calc.desempenho(v["projetado"], v["realizado"])
        saida.por_cliente.append({"cliente": nome, "baseline": calc.dinheiro(v["baseline"]),
                                  "projetado": calc.dinheiro(v["projetado"]), "realizado": calc.dinheiro(v["realizado"]),
                                  "desvio": desvio, "desvio_pct": desvio_pct, "atingimento": ating})
    saida.por_cliente.sort(key=lambda x: abs(x["desvio"]), reverse=True)
    return saida


# --- O que vai para o template / JSON ----------------------------------------------------------------------

def finance_ui(contratos, inicio: date, n_meses: int, visao: str = "faturamento", hoje: date | None = None) -> dict:
    """Dicionário consumido por templates/faturamento/previsao.html (chave finance_ui) e pelo JSON."""
    hoje = hoje or mes_atual()
    contratos = list(contratos)
    por_contrato = []
    for c in contratos:
        f = financeiro_do_contrato(c, hoje)
        por_contrato.append({"contrato_id": c.pk, "codigo": c.codigo, "cliente": c.cliente.razao_social,
                             "descricao": c.titulo, "responsavel": c.responsavel.get_full_name()
                             if c.responsavel else "", "status": c.status, **asdict(f)})
    carteira = somar([financeiro_do_contrato(c, hoje) for c in contratos]) if contratos else Financeiro().fechar()
    clientes = defaultdict(lambda: {"vigente": ZERO, "faturado": ZERO, "saldo_a_faturar": ZERO})
    for linha in por_contrato:
        for k in ("vigente", "faturado", "saldo_a_faturar"):
            clientes[linha["cliente"]][k] += linha[k]
    por_cliente = [{"cliente": nome, **v, "participacao": calc.percentual(v["vigente"], carteira.vigente)}
                   for nome, v in sorted(clientes.items(), key=lambda x: -x[1]["vigente"])]
    meses = [somar_meses(mes(inicio), i) for i in range(n_meses)]
    d = desempenho(contratos, meses, visao, hoje)
    return {**asdict(carteira), "mes_referencia": hoje, "contratos": por_contrato, "por_cliente": por_cliente,
            "performance": [asdict(m) for m in d.meses], "performance_baseline": d.baseline,
            "desvios_contratos": d.por_contrato, "desvios_clientes": d.por_cliente}


# --- Aba Planejamento do contrato (D44) -------------------------------------------------------------------

def _texto_situacao(m, hoje, fat, bm_saldo, bm_aprov, em_aprov, proj, a_reprog):
    if fat > 0:
        return ("faturado", "Faturado") if bm_saldo <= 0 else ("parcial", "Faturado em parte")
    if bm_aprov > 0:
        return "bm_aprovado", "BM aprovado"
    if em_aprov > 0:
        return "bm_em_aprovacao", "BM em aprovação"
    if m < hoje and a_reprog > 0:
        return "nao_realizado", "Não realizado: reprogramar"
    if proj > 0:
        return "projetado", "Projetado"
    return "vazio", "Sem programação"


def planejamento_do_contrato(contrato, hoje: date | None = None) -> dict:
    """Uma linha por mês: baseline, projeção (editável a partir do mês atual), BM aprovado e faturado
    (travados: vêm dos BMs e das NFs) e desvio do mês encerrado. Mês futuro nunca tem desvio."""
    from faturamento.models import AlocacaoNF, AlteracaoProjecao, Lancamento
    from faturamento.servicos import mes_do_bm
    from medicoes.models import BM
    hoje = hoje or mes_atual()
    linhas = linhas_do_contrato(contrato)
    f = financeiro_do_contrato(contrato, hoje, linhas)

    def por_mes(origem):
        saida = defaultdict(lambda: ZERO)
        for l in linhas:
            if l.origem == origem:
                saida[l.competencia] += l.faturamento
        return saida

    proj = defaultdict(lambda: ZERO)
    for l in contrato.lancamentos.filter(tipo=Lancamento.Tipo.PROJECAO):
        proj[mes(l.competencia)] += l.valor_nf
    em_aprov, faturado = por_mes("bm_em_aprovacao"), por_mes("faturado")
    bm_saldo, a_reprog = por_mes("bm_aprovado"), por_mes("projecao_a_reprogramar")
    # BM aprovado no mês de faturamento: a parte com NF no mês da NF; o saldo sem NF no mês previsto do BM.
    # (Um BM que consolida meses anteriores aparece onde foi faturado, não todo no mês da medição.)
    bm_aprov = defaultdict(lambda: ZERO, bm_saldo)
    for a in (AlocacaoNF.objects.filter(bm__contrato=contrato, bm__status__in=BM.APROVADOS,
                                        nf__status=NotaFiscal.Status.EMITIDA).select_related("nf")):
        bm_aprov[mes(a.nf.competencia)] += a.valor
    cobertura = defaultdict(lambda: ZERO)  # o que abate a projeção do mês, igual à previsão (linhas_do_contrato)
    for b in contrato.bms.filter(status__in=BM.APROVADOS):
        cobertura[mes_do_bm(b)] += calc.dinheiro(b.liquido or ZERO)
    for l in linhas:  # projeção de mês passado sem BM nenhum também está "a reprogramar"
        if l.origem == "projecao" and l.competencia < hoje:
            a_reprog[l.competencia] += l.faturamento

    baselines = list(PrevisaoVersao.objects.filter(contrato=contrato, baseline=True)
                     .select_related("criada_por").order_by("-criada_em"))
    com_dado = [m for serie in (proj, bm_aprov, em_aprov, faturado) for m, v in serie.items() if v]
    if baselines:
        com_dado += list(PrevisaoVersaoLinha.objects.filter(versao__in=baselines)
                         .values_list("competencia", flat=True).distinct())
    inicio, fim = min(com_dado + [hoje]), max(com_dado + [hoje])
    meses, m = [], inicio
    while m <= fim:
        meses.append(m)
        m = somar_meses(m, 1)
    base_mes = {x.mes: x.baseline for x in desempenho([contrato], meses, "faturamento", hoje).meses} \
        if baselines else {}

    tabela = []
    for m in meses:
        b = base_mes.get(m) if baselines else None
        p, fat = calc.dinheiro(proj[m]), calc.dinheiro(faturado[m])
        desvio = None
        if m < hoje:
            desvio = calc.dinheiro(fat - (b if b is not None else p))
        codigo, texto = _texto_situacao(m, hoje, fat, bm_saldo[m], bm_aprov[m], em_aprov[m], p, a_reprog[m])
        tabela.append({
            "mes": m, "chave": f"{m:%Y-%m}", "rotulo": rotulo_mes(m), "editavel": m >= hoje,
            "baseline": b, "projecao": p, "bm_aprovado": calc.dinheiro(bm_aprov[m]),
            "bm_em_aprovacao": calc.dinheiro(em_aprov[m]), "faturado": fat, "desvio": desvio,
            "a_reprogramar": calc.dinheiro(a_reprog[m]),
            "cobertura_bm": calc.dinheiro(cobertura[m] + em_aprov[m]),  # o que o BM do mês já cobre da projeção
            "situacao": codigo, "situacao_texto": texto})
    soma = lambda k: calc.dinheiro(sum((x[k] or ZERO for x in tabela), ZERO))  # noqa: E731
    return {
        "financeiro": f, "meses": tabela, "mes_atual": hoje,
        "totais": {k: soma(k) for k in ("baseline", "projecao", "bm_aprovado", "faturado")},
        "tem_baseline": bool(baselines), "baselines": baselines,
        "fixo_programado": calc.dinheiro(f.bm_aprovado_nao_faturado + f.bm_em_aprovacao),
        "historico": list(AlteracaoProjecao.objects.filter(contrato=contrato).select_related("usuario")[:300]),
    }
