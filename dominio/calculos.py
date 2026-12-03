"""Regras de cálculo financeiro do Super App.

Funções puras, sem Django e sem banco: recebem e devolvem Decimal.
Toda regra aqui tem teste em dominio/tests.py. A IA nunca substitui estes cálculos.

Arredondamento: 2 casas, meio para cima (igual ao ROUND do Excel).
Totais somam valores já arredondados.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable

CENTAVO = Decimal("0.01")
QTD = Decimal("0.0001")
ZERO = Decimal("0.00")
CEM = Decimal("100")


class RegraViolada(ValueError):
    """Entrada que quebra uma regra de negócio (ex.: medir acima do saldo)."""


def d(valor) -> Decimal:
    """Converte para Decimal sem passar por float."""
    if isinstance(valor, Decimal):
        return valor
    if valor is None or valor == "":
        return Decimal("0")
    if isinstance(valor, float):
        return Decimal(repr(valor))
    return Decimal(str(valor))


def dinheiro(valor) -> Decimal:
    return d(valor).quantize(CENTAVO, rounding=ROUND_HALF_UP)


def quantidade(valor) -> Decimal:
    return d(valor).quantize(QTD, rounding=ROUND_HALF_UP)


def percentual_de(base, percentual) -> Decimal:
    """Ex.: 5% de 2.206.067,02 = 110.303,35."""
    return dinheiro(d(base) * d(percentual) / CEM)


# --------------------------------------------------------------------------- medição por item

CRITERIO_QUANTIDADE = "quantidade"
CRITERIO_PERCENTUAL = "percentual"


def valor_medido_item(criterio: str, medida, preco_unitario, valor_item) -> Decimal:
    """Valor de uma medição de item.

    quantidade: medida = quantidade medida × preço unitário.
    percentual: medida = % do item (incremental) × valor do item.
    """
    if criterio == CRITERIO_QUANTIDADE:
        return dinheiro(d(medida) * d(preco_unitario))
    if criterio == CRITERIO_PERCENTUAL:
        return percentual_de(valor_item, medida)
    raise RegraViolada(f"Critério de medição desconhecido: {criterio}")


def capacidade_item(criterio: str, quantidade_contratada) -> Decimal:
    """O máximo que um item aceita medir: a quantidade contratada ou 100%."""
    return d(quantidade_contratada) if criterio == CRITERIO_QUANTIDADE else CEM


def validar_saldo(criterio: str, quantidade_contratada, anterior, atual) -> None:
    """Impede medir acima do saldo (anterior + atual > contratado)."""
    if d(atual) < 0:
        raise RegraViolada("A medição do período não pode ser negativa.")
    limite = capacidade_item(criterio, quantidade_contratada)
    if d(anterior) + d(atual) > limite:
        saldo = limite - d(anterior)
        unidade = "%" if criterio == CRITERIO_PERCENTUAL else ""
        raise RegraViolada(f"Medição acima do saldo: saldo disponível {saldo.normalize()}{unidade}.")


@dataclass(frozen=True)
class LinhaBM:
    contratado: Decimal
    anterior: Decimal
    atual: Decimal

    @property
    def acumulado(self) -> Decimal:
        return dinheiro(self.anterior + self.atual)

    @property
    def residual(self) -> Decimal:
        return dinheiro(self.contratado - self.acumulado)

    @property
    def percentual_acumulado(self) -> Decimal:
        if not self.contratado:
            return Decimal("0")
        return (self.acumulado / self.contratado * CEM).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def glosa(proposto, aceito) -> Decimal:
    """Aprovação parcial: o aceito não passa do proposto; a diferença é glosa."""
    proposto, aceito = dinheiro(proposto), dinheiro(aceito)
    if aceito < 0:
        raise RegraViolada("Valor aceito não pode ser negativo.")
    if aceito > proposto:
        raise RegraViolada("Valor aceito maior que o proposto.")
    return proposto - aceito


# --------------------------------------------------------------------------- valor líquido do BM

def amortizacao_adiantamento(medicao, pct_amortizacao, saldo_a_amortizar) -> Decimal:
    """% da medição, limitado ao que ainda falta amortizar do adiantamento."""
    calculado = percentual_de(medicao, pct_amortizacao)
    return max(ZERO, min(calculado, dinheiro(saldo_a_amortizar)))


@dataclass(frozen=True)
class ResumoBM:
    medicao: Decimal
    desconto_direto: Decimal
    retencao: Decimal
    amortizacao: Decimal
    faturamento_direto: Decimal = ZERO

    @property
    def liquido(self) -> Decimal:
        """A receber no BM: medição − faturamento direto (pago pelo cliente ao fornecedor)
        − desconto direto (NFs de terceiros) − retenção − amortização."""
        return dinheiro(self.medicao - self.faturamento_direto - self.desconto_direto
                        - self.retencao - self.amortizacao)


@dataclass(frozen=True)
class ResumoBloco:
    """Fechamento de um bloco de faturamento (uma empresa, ou o faturamento direto) num BM."""
    medicao: Decimal
    retencao: Decimal
    amortizacao: Decimal
    direto: bool = False

    @property
    def a_receber(self) -> Decimal:
        """Bloco próprio: medição − retenção − amortização. Bloco direto: o cliente paga o
        fornecedor, então só os descontos (se houver) pesam na NF da empresa principal."""
        base = ZERO if self.direto else self.medicao
        return dinheiro(base - self.retencao - self.amortizacao)


def resumo_bloco(medicao, pct_retencao, pct_amortizacao, saldo_a_amortizar, direto=False) -> ResumoBloco:
    medicao = dinheiro(medicao)
    return ResumoBloco(medicao=medicao, retencao=percentual_de(medicao, pct_retencao),
                       amortizacao=amortizacao_adiantamento(medicao, pct_amortizacao, saldo_a_amortizar),
                       direto=direto)


def consolidar(blocos, desconto_direto=0) -> ResumoBM:
    """Soma os blocos de um BM num resumo único."""
    blocos = list(blocos)
    soma = lambda f: dinheiro(sum((getattr(b, f) for b in blocos), ZERO))
    return ResumoBM(medicao=soma("medicao"), desconto_direto=dinheiro(desconto_direto),
                    retencao=soma("retencao"), amortizacao=soma("amortizacao"),
                    faturamento_direto=dinheiro(sum((b.medicao for b in blocos if b.direto), ZERO)))


def resumo_bm(medicao, desconto_direto, pct_retencao, pct_amortizacao, saldo_a_amortizar,
              base_retencao=None) -> ResumoBM:
    medicao = dinheiro(medicao)
    base = medicao if base_retencao is None else dinheiro(base_retencao)
    return ResumoBM(
        medicao=medicao,
        desconto_direto=dinheiro(desconto_direto),
        retencao=percentual_de(base, pct_retencao),
        amortizacao=amortizacao_adiantamento(medicao, pct_amortizacao, saldo_a_amortizar),
    )


# --------------------------------------------------------------------------- residuais do contrato

@dataclass(frozen=True)
class Residuais:
    a_medir: Decimal
    medido_nao_faturado: Decimal
    a_faturar: Decimal
    a_receber: Decimal


def residuais(contrato_vigente, medido_aprovado, faturado, recebido) -> Residuais:
    """PRD §4: contrato de 10 mi, 6 medidos, 4,5 faturados, 3,5 recebidos → 4 / 1,5 / 5,5 / 1."""
    contrato_vigente, medido_aprovado = dinheiro(contrato_vigente), dinheiro(medido_aprovado)
    faturado, recebido = dinheiro(faturado), dinheiro(recebido)
    return Residuais(
        a_medir=contrato_vigente - medido_aprovado,
        medido_nao_faturado=medido_aprovado - faturado,
        a_faturar=contrato_vigente - faturado,
        a_receber=faturado - recebido,
    )


def a_faturar_nome_proprio(a_medir_escopo_proprio, adiantamento, amortizado,
                           retencao_retida, faturamento_direto_a_comprar=0) -> Decimal:
    """Quanto ainda sai em NF da I9TMG num contrato com adiantamento, retenção e faturamento direto.

    = medição a fazer do escopo próprio − adiantamento ainda não amortizado
      + retenção já retida (liberada no final) + faturamento direto que a I9TMG vai comprar.
    """
    a_amortizar = dinheiro(adiantamento) - dinheiro(amortizado)
    return dinheiro(dinheiro(a_medir_escopo_proprio) - a_amortizar + dinheiro(retencao_retida)
                    + dinheiro(faturamento_direto_a_comprar))


# --------------------------------------------------------------------------- recebimento

def vencimento(data_nf: date, prazo_dias: int, dias_pagamento: Iterable[int] = ()) -> date:
    """Data da NF + prazo; se o cliente só paga em certos dias (0=segunda … 6=domingo), o próximo válido."""
    venc = data_nf + timedelta(days=int(prazo_dias))
    dias = set(int(x) for x in dias_pagamento)
    if dias:
        for _ in range(7):
            if venc.weekday() in dias:
                break
            venc += timedelta(days=1)
    return venc


def recebimento_liquido(valor_nf, pct_adiantamento=0, pct_retencao=0, outros_descontos=0) -> Decimal:
    valor_nf = dinheiro(valor_nf)
    return dinheiro(valor_nf - percentual_de(valor_nf, pct_adiantamento)
                    - percentual_de(valor_nf, pct_retencao) - dinheiro(outros_descontos))


# --------------------------------------------------------------------------- custo e margem

def eac(realizado, comprometido_aberto, a_comprometer) -> Decimal:
    return dinheiro(d(realizado) + d(comprometido_aberto) + d(a_comprometer))


def margem(receita, custo) -> tuple[Decimal, Decimal]:
    """(resultado, margem %) com a margem em 1 casa, como no PRD (19%)."""
    receita, custo = dinheiro(receita), dinheiro(custo)
    resultado = receita - custo
    if not receita:
        return resultado, Decimal("0.0")
    return resultado, (resultado / receita * CEM).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def margem_carteira(pares: Iterable[tuple]) -> Decimal:
    """Margem consolidada = soma dos resultados ÷ soma das receitas (nunca média de margens)."""
    receitas = custos = Decimal("0")
    for receita, custo in pares:
        receitas += dinheiro(receita)
        custos += dinheiro(custo)
    return margem(receitas, custos)[1]


# --- Painel executivo e Realizado × Projetado (D32–D34) ---------------------------------------------------

TOLERANCIA_COBERTURA = Decimal("1.00")


def percentual(parte, total) -> Decimal | None:
    """parte ÷ total em %, 2 casas. Total zero = sem indicador (None), nunca divisão por zero."""
    if not total:
        return None
    return (Decimal(parte) / Decimal(total) * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def cobertura(saldo_a_faturar, programado):
    """Quanto do saldo a faturar está programado.

    Retorna (sem_programacao, pct, status). status: integral | parcial | sem_programacao | acima_do_saldo |
    sem_saldo. Tolerância de R$ 1,00 para arredondamentos.
    """
    saldo, programado = dinheiro(saldo_a_faturar), dinheiro(programado)
    sem = saldo - programado
    if abs(saldo) <= TOLERANCIA_COBERTURA and abs(programado) <= TOLERANCIA_COBERTURA:
        return ZERO, None, "sem_saldo"
    if sem < -TOLERANCIA_COBERTURA:
        status = "acima_do_saldo"
    elif abs(sem) <= TOLERANCIA_COBERTURA:
        status = "integral"
    elif programado <= TOLERANCIA_COBERTURA:
        status = "sem_programacao"
    else:
        status = "parcial"
    return sem, percentual(programado, saldo) if saldo > 0 else None, status


def desempenho(projetado, realizado):
    """Desvio (R$), desvio (%) e atingimento (%) de um mês encerrado: realizado contra projetado."""
    projetado, realizado = dinheiro(projetado or 0), dinheiro(realizado or 0)
    desvio = realizado - projetado
    return desvio, percentual(desvio, projetado), percentual(realizado, projetado)


# --- Planejamento do contrato (D44) ---------------------------------------------------------------------------

def distribuir(valor, partes: int) -> list[Decimal]:
    """Divide um valor em partes iguais, em centavos; a sobra do arredondamento vai para a última parte.
    A soma das partes é sempre igual ao valor (nada se perde nem se cria)."""
    valor, partes = dinheiro(valor), int(partes)
    if partes <= 0:
        raise RegraViolada("Escolha ao menos um mês para distribuir.")
    parte = (valor / partes).quantize(CENTAVO, rounding=ROUND_HALF_UP)
    if abs(parte) * (partes - 1) > abs(valor):  # arredondamento para cima não pode passar do total
        parte = (valor / partes).quantize(CENTAVO, rounding="ROUND_DOWN")
    return [parte] * (partes - 1) + [valor - parte * (partes - 1)]


def proporcional(valor, novo_total, antigo_total) -> Decimal:
    """Reajusta um valor associado (ex.: descontos de uma projeção) quando o total muda de antigo para novo."""
    if not antigo_total:
        return ZERO
    return dinheiro(d(valor) * d(novo_total) / d(antigo_total))


# --------------------------------------------------------------------------- compras × budget (etapa 4a)

def _texto(valor) -> str:
    """Minúsculas e sem acento, para comparar textos que vêm do Omie."""
    import unicodedata

    texto = unicodedata.normalize("NFKD", str(valor or ""))
    return "".join(ch for ch in texto if not unicodedata.combining(ch)).strip().lower()


def pedido_conta(situacao: str, aprovacao: str) -> bool:
    """Pedido cancelado ou reprovado não compromete o budget."""
    return "cancel" not in _texto(situacao) and "reprov" not in _texto(aprovacao)


def pedido_aprovado(aprovacao: str) -> bool:
    """Só "Aprovado" conta como comprado; o resto (não solicitada, aguardando) fica em aprovação."""
    return _texto(aprovacao) == "aprovado"


def pedido_entregue(situacao: str) -> bool:
    """Recebido por completo ou encerrado ("Recebido Parcialmente" ainda está pendente)."""
    s = _texto(situacao)
    return (s.startswith("recebido") and "parcial" not in s) or s.startswith("encerrad") or "conclu" in s


def pedido_atrasado(situacao: str, previsao_entrega: date | None, hoje: date) -> bool:
    """Atrasado pelo próprio Omie ou com a previsão vencida e ainda sem receber tudo.
    Sem situação (relatório sem essa coluna) não dá para saber se já chegou: não marca atraso."""
    s = _texto(situacao)
    if not s:
        return False
    if "atrasad" in s:
        return True
    if "cancel" in s or pedido_entregue(situacao):
        return False
    return bool(previsao_entrega and previsao_entrega < hoje)


def partes_do_pedido(valor_pedido, itens: Iterable[tuple]) -> list[tuple]:
    """Partes (categoria, valor) de um pedido a partir dos itens classificados (None = a classificar).

    Se a soma dos itens não fecha com o valor do pedido (ex.: pedido alterado no Omie depois da
    exportação por item), a diferença vai para "a classificar": o total nunca diverge do Omie.
    """
    valor = dinheiro(valor_pedido)
    partes = [(cat or None, dinheiro(v)) for cat, v in itens]
    diferenca = valor - sum((v for _, v in partes), ZERO)
    if diferenca or not partes:
        partes.append((None, diferenca))
    return partes


# Faixas de acompanhamento do consumo do budget (item 14 da especificação): referência inicial, não bloqueio.
FAIXAS_CONSUMO = ((Decimal("80"), "normal", "Normal"), (Decimal("95"), "atencao", "Atenção"),
                  (Decimal("100"), "avaliar", "Avaliar o restante"))


def faixa_consumo(pct) -> tuple[str, str]:
    """(código, rótulo) da faixa do % comprometido. Sem budget = sem referência (não é desempenho zero)."""
    if pct is None:
        return "sem_referencia", "Sem budget de referência"
    for limite, codigo, rotulo in FAIXAS_CONSUMO:
        if (pct < limite) if codigo != "avaliar" else (pct <= limite):
            return codigo, rotulo
    return "desvio", "Acima do budget"


@dataclass
class LinhaCompras:
    """Budget × compras de um recorte (categoria, grupo, contrato…). Sem budget vigente, saldos e percentuais
    ficam None: ausência de referência, nunca zero de desempenho nem "economia"."""
    categoria: str | None  # None = a classificar
    orcado: Decimal = ZERO  # budget vigente
    comprado: Decimal = ZERO  # pedidos aprovados
    em_aprovacao: Decimal = ZERO
    orcado_original: Decimal = ZERO  # 1ª revisão do budget

    @property
    def tem_referencia(self) -> bool:
        return self.orcado > 0

    @property
    def variacao_budget(self) -> Decimal:
        return self.orcado - self.orcado_original

    @property
    def saldo_apos_aprovados(self) -> Decimal | None:
        return self.orcado - self.comprado if self.tem_referencia else None

    @property
    def saldo_com_pendencias(self) -> Decimal | None:
        return self.orcado - self.comprometido if self.tem_referencia else None

    @property
    def pct_comprado(self) -> Decimal | None:
        return percentual(self.comprado, self.orcado)

    @property
    def pct_comprometido(self) -> Decimal | None:
        return percentual(self.comprometido, self.orcado)

    @property
    def desvio(self) -> Decimal | None:
        """Quanto o comprometido passou do budget (só o excesso; nunca negativo)."""
        if not self.tem_referencia:
            return None
        return max(self.comprometido - self.orcado, ZERO)

    @property
    def faixa(self) -> tuple[str, str]:
        return faixa_consumo(self.pct_comprometido)

    @property
    def comprometido(self) -> Decimal:
        return self.comprado + self.em_aprovacao

    @property
    def saldo(self) -> Decimal:
        """Quanto ainda cabe comprar. Negativo = acima do budget."""
        return self.orcado - self.comprometido

    @property
    def pct(self) -> Decimal | None:
        if not self.orcado:
            return None
        return (self.comprometido / self.orcado * CEM).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)

    @property
    def acima_do_budget(self) -> bool:
        return bool(self.orcado) and self.comprometido > self.orcado

    @property
    def fora_do_budget(self) -> bool:
        """Compra numa categoria que não tem budget."""
        return self.categoria is not None and not self.orcado and bool(self.comprometido)


def resumo_compras(orcado: dict, partes: Iterable[tuple], orcado_original: dict | None = None
                   ) -> tuple[list[LinhaCompras], LinhaCompras]:
    """Budget × pedidos por categoria (ou qualquer outro recorte).

    orcado: {chave: budget vigente} na ordem em que deve aparecer; orcado_original: {chave: 1ª revisão}.
    partes: (chave ou None, valor, aprovado) de cada pedido que conta (já sem cancelados).
    Devolve (linhas, total). "A classificar" (None) vem por último.
    """
    orcado_original = orcado_original or {}
    linhas = {cat: LinhaCompras(cat, orcado=dinheiro(v), orcado_original=dinheiro(orcado_original.get(cat, 0)))
              for cat, v in orcado.items()}
    for cat, v in orcado_original.items():
        linhas.setdefault(cat, LinhaCompras(cat, orcado_original=dinheiro(v)))
    for cat, valor, aprovado in partes:
        linha = linhas.setdefault(cat, LinhaCompras(cat))
        if aprovado:
            linha.comprado += dinheiro(valor)
        else:
            linha.em_aprovacao += dinheiro(valor)
    ordem = [l for c, l in linhas.items() if c is not None] + ([linhas[None]] if None in linhas else [])
    total = LinhaCompras("total", orcado=sum((l.orcado for l in ordem), ZERO),
                         comprado=sum((l.comprado for l in ordem), ZERO),
                         em_aprovacao=sum((l.em_aprovacao for l in ordem), ZERO),
                         orcado_original=sum((l.orcado_original for l in ordem), ZERO))
    return ordem, total


# --------------------------------------------------------------------------- consolidado de compras (Fase 1)

PREVISTO, NAO_PREVISTO, SEM_BUDGET = "previsto", "nao_previsto", "sem_budget"


def classe_da_compra(orcado_da_categoria, contrato_tem_budget: bool) -> str:
    """Classifica a compra no nível contrato × categoria, antes de somar contratos.

    previsto: o contrato tem budget nesta categoria; nao_previsto: tem budget, mas não nesta categoria;
    sem_budget: o contrato não tem budget vigente. Assim, a compra de um contrato não consome o budget de outro.
    """
    if d(orcado_da_categoria) > 0:
        return PREVISTO
    return NAO_PREVISTO if contrato_tem_budget else SEM_BUDGET


@dataclass
class Consolidado:
    """Budget × compras somando contratos sem misturar o que não é comparável.

    Saldo, percentual e desvio usam só as compras previstas. comparavel=False (ex.: grupo sem budget detalhado,
    empresa compradora) = sem referência: os valores comprados aparecem, a comparação não.
    """
    chave: object = None
    rotulo: str = ""
    orcado: Decimal = ZERO
    orcado_original: Decimal = ZERO
    comprado_previsto: Decimal = ZERO
    em_aprovacao_previsto: Decimal = ZERO
    comprado_nao_previsto: Decimal = ZERO
    em_aprovacao_nao_previsto: Decimal = ZERO
    comprado_sem_budget: Decimal = ZERO
    em_aprovacao_sem_budget: Decimal = ZERO
    comparavel: bool = True

    def somar(self, classe: str, comprado=ZERO, em_aprovacao=ZERO, orcado=ZERO, orcado_original=ZERO):
        self.orcado += dinheiro(orcado)
        self.orcado_original += dinheiro(orcado_original)
        sufixo = {PREVISTO: "previsto", NAO_PREVISTO: "nao_previsto", SEM_BUDGET: "sem_budget"}[classe]
        setattr(self, f"comprado_{sufixo}", getattr(self, f"comprado_{sufixo}") + dinheiro(comprado))
        setattr(self, f"em_aprovacao_{sufixo}", getattr(self, f"em_aprovacao_{sufixo}") + dinheiro(em_aprovacao))
        return self

    def incorporar(self, outro: "Consolidado"):
        for campo in ("orcado", "orcado_original", "comprado_previsto", "em_aprovacao_previsto",
                      "comprado_nao_previsto", "em_aprovacao_nao_previsto", "comprado_sem_budget",
                      "em_aprovacao_sem_budget"):
            setattr(self, campo, getattr(self, campo) + getattr(outro, campo))
        return self

    @property
    def comprado(self) -> Decimal:
        return self.comprado_previsto + self.comprado_nao_previsto + self.comprado_sem_budget

    @property
    def em_aprovacao(self) -> Decimal:
        return self.em_aprovacao_previsto + self.em_aprovacao_nao_previsto + self.em_aprovacao_sem_budget

    @property
    def comprometido(self) -> Decimal:
        return self.comprado + self.em_aprovacao

    @property
    def comprometido_previsto(self) -> Decimal:
        return self.comprado_previsto + self.em_aprovacao_previsto

    @property
    def nao_previsto(self) -> Decimal:
        return self.comprado_nao_previsto + self.em_aprovacao_nao_previsto

    @property
    def sem_budget(self) -> Decimal:
        return self.comprado_sem_budget + self.em_aprovacao_sem_budget

    @property
    def tem_referencia(self) -> bool:
        return self.comparavel and self.orcado > 0

    @property
    def variacao_budget(self) -> Decimal | None:
        return self.orcado - self.orcado_original if self.comparavel else None

    @property
    def saldo_apos_aprovados(self) -> Decimal | None:
        return self.orcado - self.comprado_previsto if self.tem_referencia else None

    @property
    def saldo_com_pendencias(self) -> Decimal | None:
        return self.orcado - self.comprometido_previsto if self.tem_referencia else None

    @property
    def pct_comprado(self) -> Decimal | None:
        return percentual(self.comprado_previsto, self.orcado) if self.tem_referencia else None

    @property
    def pct_comprometido(self) -> Decimal | None:
        return percentual(self.comprometido_previsto, self.orcado) if self.tem_referencia else None

    @property
    def desvio(self) -> Decimal | None:
        if not self.tem_referencia:
            return None
        return max(self.comprometido_previsto - self.orcado, ZERO)

    @property
    def acima_do_budget(self) -> bool:
        return self.tem_referencia and self.comprometido_previsto > self.orcado

    @property
    def faixa(self) -> tuple[str, str]:
        if not self.comparavel:
            return "nao_comparavel", "Budget não detalhado neste nível"
        return faixa_consumo(self.pct_comprometido)
