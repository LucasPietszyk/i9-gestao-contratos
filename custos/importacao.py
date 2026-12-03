"""Importação do budget de compras e dos pedidos de compra do Omie, com prévia.

Nada é gravado sem confirmação. As duas leituras devolvem dados prontos para guardar na sessão
(só texto e número), e a gravação recebe esses dados de volta.

Budget de compras (planilha do orçamentista, aba "Budget Passado Compras"):
  as seções são achadas pelo título ("1. EQUIPAMENTOS…", "2. COMPONENTES…", "3. MONTAGEM…",
  "4. EQUIPAMENTOS DE IÇAMENTO", "5. LOCAÇÕES", "6. FRETE…"), não pelo número da linha.
  O baseline é a soma das linhas; a diferença para o resumo da planilha exige justificativa.

Pedidos do Omie (sem API), dois formatos aceitos:
  - listagem "Pedidos de Compra" (uma linha por pedido): cada pedido vira um item único;
  - relatório "Pedidos de Compra e Importação de Mercadorias – Por Previsão de Entrega" com o campo
    Projeto (uma linha por item), inclusive como tabela dinâmica (pedido e fornecedor só na 1ª linha do
    grupo): substitui o item único pelos itens reais.
  O pedido se liga ao contrato pelo projeto do Omie (ProjetoOmie, lembrado entre importações).
  Depois de gravar, os itens são classificados automaticamente (dominio/classificacao.py).
"""
import re
from collections import OrderedDict
from datetime import date, datetime
from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from openpyxl import load_workbook

from contratos.importacao import numero
from custos.models import (Categoria, EmpresaCompradora, ImportacaoOmie, ItemPedido, LinhaOrcamento, OrcamentoCompras, Origem,
                           PedidoCompra, ProjetoOmie, SugestaoCategoria)
from dominio import calculos as calc
from dominio.classificacao import grupo_do_budget, por_regra

C = Categoria


def _norm(texto):
    return re.sub(r"\s+", " ", calc._texto(texto))


def _codigo(valor):
    """1 → "1"; 1.0 → "1"; "1.10" fica "1.10"."""
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    if isinstance(valor, int):
        return str(valor)
    return str(valor or "").strip()


def _linhas_planilha(arquivo):
    wb = load_workbook(arquivo, data_only=True, read_only=True)
    ws = wb.worksheets[0]
    linhas = [list(r) for r in ws.iter_rows(values_only=True)]
    wb.close()
    return linhas


# =========================================================================== budget de compras

TITULO_SECAO = re.compile(r"^\s*(\d+)\.\s+(\S.*)$")
SECOES = [  # (início do título normalizado, chave, nome na tela) — "equipamentos de icamento" antes de "equipamentos"
    ("equipamentos de icamento", "icamento", "Içamento"),
    ("equipamentos", "equipamentos", "Equipamentos"),
    ("componentes", "componentes", "Componentes"),
    ("montagem", "montagem", "Montagem"),
    ("locac", "locacoes", "Locações"),
    ("frete", "frete", "Frete"),
]
CATEGORIA_FIXA = {"icamento": C.ICAMENTO, "locacoes": C.LOCACOES, "frete": C.FRETE}
# linhas do resumo da planilha → origem das linhas importadas
RESUMO = [(r"\baco\b", "equipamentos:aco"), (r"usinagem", "equipamentos:usinagem"),
          (r"pintura", "equipamentos:pintura"), (r"componente", "componentes"), (r"montagem", "montagem"),
          (r"icamento", "icamento"), (r"locac", "locacoes"), (r"frete", "frete")]
NOME_ORIGEM = {"equipamentos:aco": "Aço", "equipamentos:usinagem": "Usinagem", "equipamentos:pintura": "Pintura",
               "componentes": "Componentes", "montagem": "Montagem", "icamento": "Equipamentos de içamento",
               "locacoes": "Locações", "frete": "Frete / logística"}


def _secao(texto):
    m = TITULO_SECAO.match(str(texto or ""))
    if not m:
        return None
    titulo = _norm(m.group(2))
    for inicio, chave, nome in SECOES:
        if titulo.startswith(inicio):
            return chave, nome
    return None


def _colunas(cabecalho):
    """Posição das colunas de uma seção pelo título."""
    cols = {}
    for i, t in enumerate(cabecalho):
        n = _norm(t)
        if not n:
            continue
        if n == "item":
            cols.setdefault("codigo", i)
        elif n.startswith("descri") or "componente" in n:
            cols.setdefault("descricao", i)
        elif n.startswith("qtd"):
            cols.setdefault("quantidade", i)
        elif n.startswith("un"):
            cols.setdefault("unidade", i)
        elif n.startswith("peso compra"):
            cols.setdefault("peso_aco", i)
        elif n.startswith("peso") and "pintura" in n:
            cols.setdefault("peso_pintura", i)
        elif n.startswith("aco"):
            cols.setdefault("aco", i)
        elif n.startswith("usinagem"):
            cols.setdefault("usinagem", i)
        elif n.startswith("pintura"):
            cols.setdefault("pintura", i)
        elif "budget compra" in n or n.startswith("valor"):
            cols.setdefault("valor", i)
    return cols


def _categoria_montagem(descricao):
    t = _norm(descricao)
    if re.search(r"\bmo\b|mao de obra|equipe", t):
        return C.MONTAGEM_MO
    if re.search(r"calculo|\bart\b|engenharia|projeto", t):
        return C.ENGENHARIA
    return C.MONTAGEM_DESPESAS


def ler_budget(arquivo):
    """Lê a planilha e devolve a prévia: {linhas, total_resumo, resumo, erros, avisos}."""
    todas = _linhas_planilha(arquivo)
    erros, avisos, linhas = [], [], []
    resumo, total_resumo = {}, Decimal("0")

    # resumo da planilha (antes da primeira seção)
    for linha in todas:
        if not linha:
            continue
        nome = _norm(linha[0])
        if _secao(linha[0]):
            break
        valor = next((v for v in linha[1:] if isinstance(v, (int, float))), None)
        if valor is None or not nome:
            continue
        if nome.startswith("total geral"):
            total_resumo = calc.dinheiro(valor)
        elif not nome.startswith(("subtotal", "total", "peso", "conferencia")):
            origem = next((o for padrao, o in RESUMO if re.search(padrao, nome)), None)
            if origem:
                resumo[origem] = str(calc.dinheiro(valor))

    i = 0
    while i < len(todas):
        sec = _secao(todas[i][0] if todas[i] else "")
        if not sec:
            i += 1
            continue
        chave, nome_secao = sec
        i += 1
        while i < len(todas) and not any(c not in (None, "") for c in todas[i]):
            i += 1
        if i >= len(todas):
            break
        cols = _colunas(todas[i])
        i += 1
        bruto = []
        while i < len(todas) and not _secao(todas[i][0] if todas[i] else ""):
            l = todas[i]
            i += 1
            if not l or _norm(l[0]).startswith(("total", "subtotal")):
                continue
            def cel(campo, l=l):
                idx = cols.get(campo)
                return l[idx] if idx is not None and idx < len(l) else None
            codigo, descricao = _codigo(cel("codigo")), str(cel("descricao") or "").strip()
            if not codigo and not descricao:
                continue
            bruto.append((codigo, descricao, cel))
        if "valor" not in cols and chave != "equipamentos":
            erros.append(f"Seção \"{nome_secao}\": coluna de valor (BUDGET COMPRA) não encontrada.")
            continue
        linhas.extend(_linhas_da_secao(chave, nome_secao, bruto, avisos))

    if not linhas:
        erros.append("Nenhuma linha de budget encontrada. Confira se é a planilha de budget de compras "
                     "(seções \"1. EQUIPAMENTOS\", \"2. COMPONENTES\", \"3. MONTAGEM\"…).")
    for n, l in enumerate(linhas):
        l["idx"] = n
    # resumo da planilha × soma das linhas, por origem
    por_origem = OrderedDict()
    for l in linhas:
        por_origem[l["origem"]] = por_origem.get(l["origem"], Decimal("0")) + Decimal(l["valor"])
    for origem, valor in resumo.items():
        soma = por_origem.get(origem, Decimal("0"))
        if abs(Decimal(valor) - soma) > Decimal("0.01"):
            avisos.append(f"Resumo da planilha: {NOME_ORIGEM[origem]} R$ {_br(valor)} × soma das linhas "
                          f"R$ {_br(soma)} (diferença R$ {_br(Decimal(valor) - soma)}).")
    return {"linhas": linhas, "total_resumo": str(total_resumo), "erros": erros, "avisos": avisos}


def _br(valor):
    texto = f"{calc.dinheiro(valor):,.2f}"
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def _linha(secao, equipamento, codigo, descricao, cel, categoria, valor, origem, peso=None):
    try:
        qtd = numero(cel("quantidade")) if cel("quantidade") not in (None, "") else Decimal("0")
    except ValueError:
        qtd = Decimal("0")
    return {"secao": secao, "equipamento": equipamento[:200], "codigo": codigo[:30], "descricao": descricao[:300],
            "grupo": grupo_do_budget(descricao, str(categoria)),
            "unidade": str(cel("unidade") or "").strip()[:12], "quantidade": str(calc.quantidade(qtd)),
            "peso_kg": str(calc.quantidade(peso)) if peso else "", "categoria": str(categoria),
            "valor": str(calc.dinheiro(valor)), "origem": origem}


def _valor(v):
    try:
        return numero(v)
    except ValueError:
        return Decimal("0")


def _linhas_da_secao(chave, nome_secao, bruto, avisos):
    linhas = []
    if chave == "equipamentos":
        grupo = ""
        for codigo, descricao, cel in bruto:
            if "." not in codigo:
                grupo = descricao
                continue
            for campo, categoria, peso_campo in (("aco", C.ACO, "peso_aco"), ("usinagem", C.USINAGEM, None),
                                                 ("pintura", C.PINTURA, "peso_pintura")):
                v = calc.dinheiro(_valor(cel(campo)))
                if v > 0:
                    peso = _valor(cel(peso_campo)) if peso_campo else None
                    linhas.append(_linha(nome_secao, grupo, codigo, descricao, cel, categoria, v,
                                         f"equipamentos:{campo}", peso))
        return linhas

    codigos = [c for c, _, _ in bruto if c]
    pais = {c for c in codigos for o in codigos if o.startswith(c + ".")}
    grupo, cat_grupo = "", C.COMPONENTES
    for codigo, descricao, cel in bruto:
        if chave == "componentes" and codigo and "." not in codigo:
            grupo = descricao
            cat_grupo = C.ELETRICA if re.search(r"eletric|automac", _norm(descricao)) else C.COMPONENTES
        if codigo in pais:
            filhos = sum((calc.dinheiro(_valor(c2("valor"))) for o, _, c2 in bruto
                          if o.startswith(codigo + ".") and o not in pais), Decimal("0"))
            declarado = calc.dinheiro(_valor(cel("valor")))
            if declarado and abs(declarado - filhos) > Decimal("0.01"):
                avisos.append(f"{nome_secao} {codigo}: total informado R$ {_br(declarado)} × soma dos subitens "
                              f"R$ {_br(filhos)}. Vale a soma dos subitens.")
            continue
        v = calc.dinheiro(_valor(cel("valor")))
        if v <= 0:
            continue
        if chave == "componentes":
            categoria = C.PINTURA if "pintura" in _norm(descricao) else cat_grupo
        elif chave == "montagem":
            categoria = _categoria_montagem(descricao)
        else:
            categoria = CATEGORIA_FIXA[chave]
        linhas.append(_linha(nome_secao, grupo if chave == "componentes" else "", codigo, descricao or codigo,
                             cel, categoria, v, chave))
    return linhas


def ajustar_categoria(linha, categoria):
    """Troca a categoria de uma linha da prévia e recalcula o grupo pelas regras."""
    linha["categoria"] = categoria
    linha["grupo"] = grupo_do_budget(linha["descricao"], categoria)


def total_por_categoria(linhas):
    tot = OrderedDict((c, Decimal("0")) for c in Categoria.values)
    for l in linhas:
        tot[l["categoria"]] += Decimal(l["valor"])
    return [(Categoria(c).label, v) for c, v in tot.items() if v]


@transaction.atomic
def gravar_budget(contrato, previa, justificativa, usuario, arquivo=""):
    if previa["erros"]:
        raise calc.RegraViolada("Corrija os erros da prévia antes de importar.")
    linhas = previa["linhas"]
    total = calc.dinheiro(sum((Decimal(l["valor"]) for l in linhas), Decimal("0")))
    total_resumo = Decimal(previa["total_resumo"] or "0")
    justificativa = (justificativa or "").strip()
    anterior = contrato.orcamentos_compras.order_by("-numero").first()
    if anterior and not justificativa:
        raise calc.RegraViolada("Já existe budget de compras neste contrato: registre o motivo da revisão.")
    if total_resumo and total_resumo != total and not justificativa:
        raise calc.RegraViolada("A soma das linhas difere do total do resumo da planilha: registre a justificativa.")
    for o in contrato.orcamentos_compras.filter(vigente=True):
        o.vigente = False
        o.save()
    orc = OrcamentoCompras.objects.create(
        contrato=contrato, numero=(anterior.numero + 1) if anterior else 1, arquivo=arquivo[:200],
        total_linhas=total, total_resumo=total_resumo, justificativa=justificativa, vigente=True, criado_por=usuario)
    LinhaOrcamento.objects.bulk_create([
        LinhaOrcamento(orcamento=orc, ordem=n, secao=l["secao"][:80], equipamento=l.get("equipamento", ""),
                       grupo=l.get("grupo", ""), codigo=l["codigo"],
                       descricao=l["descricao"], unidade=l["unidade"], quantidade=Decimal(l["quantidade"]),
                       peso_kg=Decimal(l["peso_kg"]) if l["peso_kg"] else None, categoria=l["categoria"],
                       valor=Decimal(l["valor"]))
        for n, l in enumerate(linhas)])
    return orc


# =========================================================================== pedidos do Omie

COLUNAS = {  # campo: nomes aceitos (normalizados, sem acento), em ordem de preferência
    "numero": ["numero", "pedido de compra"],
    "valor_pedido": ["valor total do pedido"],
    "valor_item_nf": ["total da nota fiscal"],
    "valor_item_compra": ["valor total da compra/importacao"],
    "valor_item_mercadoria": ["total de mercadoria"],
    "situacao": ["situacao"],
    "situacao_aprovacao": ["situacao da aprovacao"],
    "fornecedor": ["fornecedor (nome fantasia)"],
    "fornecedor_razao": ["fornecedor (razao social)"],
    "fornecedor_cnpj": ["fornecedor (cnpj/cpf)", "cnpj/cpf", "cnpj/cpf do fornecedor"],
    "etapa": ["etapa"],
    "previsao_entrega": ["previsao de entrega", "previsao de entrega (completa)"],
    "categoria_omie": ["categoria"],
    "projeto": ["projeto"],
    "comprador": ["comprador"],
    "incluido_em": ["inclusao", "data de inclusao", "data de inclusao (completa)"],
    "aprovado_em": ["data da aprovacao", "data da aprovacao (completa)"],
    "descricao": ["descricao do produto", "descricao do produto (completa)"],
    "codigo_produto": ["codigo do produto"],
    "unidade": ["unidade"],
    "quantidade": ["quantidade"],
    "quantidade_recebida": ["quantidade recebida", "quant. recebida"],
    "valor_unitario": ["valor unitario"],
    "item": ["item"],
}
OBRIGATORIAS = {"pedido": ["numero", "valor_pedido", "projeto", "situacao_aprovacao", "fornecedor"],
                "item": ["numero", "descricao", "projeto", "fornecedor"]}
NOMES = {"numero": "Número / Pedido de Compra", "valor_pedido": "Valor Total do Pedido", "projeto": "Projeto",
         "situacao_aprovacao": "Situação da Aprovação", "fornecedor": "Fornecedor (Nome Fantasia)",
         "descricao": "Descrição do Produto"}
GRUPO_TABELA = ("numero", "fornecedor", "previsao_entrega")  # vêm só na 1ª linha do grupo na tabela dinâmica
SEM_PROJETO = {"", "n/d", "nd", "-", "sem projeto"}


def numero_pedido(valor):
    """266.0, "266" e "000266" viram "266", para casar a exportação por pedido com a por item."""
    texto = _codigo(valor)
    digitos = re.sub(r"\D", "", texto)
    return digitos.lstrip("0") or texto if digitos else texto


def _data(valor, com_hora=False):
    if valor in (None, ""):
        return None
    if isinstance(valor, datetime):
        dt = valor
    elif isinstance(valor, date):
        dt = datetime(valor.year, valor.month, valor.day)
    else:
        texto = str(valor).strip()
        for fmt in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                dt = datetime.strptime(texto, fmt)
                break
            except ValueError:
                continue
        else:
            return None
    return dt.isoformat() if com_hora else dt.date().isoformat()


def _inteiro(valor):
    try:
        n = int(Decimal(str(valor)))
        return n if n > 0 else None
    except Exception:
        return None


def ler_pedidos(arquivo):
    """Lê a exportação do Omie. Devolve {formato, empresa, pedidos, tem_situacao, erros, avisos}."""
    todas = _linhas_planilha(arquivo)
    erros, avisos = [], []
    cab_idx, cols = None, {}
    for n, linha in enumerate(todas[:15]):
        nomes = [_norm(c) for c in linha]
        if ("numero" in nomes or "pedido de compra" in nomes) and ("projeto" in nomes or "situacao" in nomes):
            cab_idx = n
            for campo, aceitos in COLUNAS.items():
                idx = next((nomes.index(a) for a in aceitos if a in nomes), None)
                if idx is not None:
                    cols[campo] = idx
            break
    vazio = {"formato": "", "empresa": "", "pedidos": [], "tem_situacao": False, "avisos": avisos, "erros": erros}
    if cab_idx is None:
        erros.append("Cabeçalho não encontrado. Exporte \"Pedidos de Compra\" ou o relatório \"Pedidos de Compra e "
                     "Importação de Mercadorias – Por Previsão de Entrega\" com o campo Projeto.")
        return vazio
    formato = "item" if "descricao" in cols else "pedido"
    if formato == "item":
        cols["valor_item"] = next((cols[c] for c in ("valor_item_nf", "valor_item_compra", "valor_item_mercadoria")
                                   if c in cols), None)
        if cols["valor_item"] is None:
            erros.append("Coluna de valor do item não encontrada (Total da Nota Fiscal, Valor Total da "
                         "Compra/Importação ou Total de Mercadoria).")
        elif "valor_item_nf" not in cols and "valor_item_compra" not in cols:
            avisos.append("Valor do item pelo Total de Mercadoria (sem IPI, frete e descontos): inclua \"Valor Total "
                          "da Compra/Importação\" no relatório.")
    faltam = [NOMES.get(c, c) for c in OBRIGATORIAS[formato] if c not in cols]
    if faltam:
        erros.append("Colunas obrigatórias ausentes: " + ", ".join(faltam) + ". Inclua no relatório do Omie.")
        vazio["formato"] = formato
        return vazio
    tem_situacao = "situacao_aprovacao" in cols
    if not tem_situacao:
        avisos.append("O relatório não tem Situação e Situação da Aprovação: pedidos já importados mantêm a situação "
                      "anterior; os novos ficam \"não informada\" (contam como em aprovação, sem alerta de atraso). "
                      "Inclua essas colunas (e Quantidade Recebida) no relatório do Omie e salve o modelo.")

    empresa = ""
    for linha in todas[:cab_idx]:
        texto = next((str(c) for c in linha if c not in (None, "")), "")
        if " - " in texto:
            empresa = texto.split(" - ")[0].strip()
            break

    def cel(l, campo):
        idx = cols.get(campo)
        return l[idx] if idx is not None and idx < len(l) else None

    pedidos = OrderedDict()
    ignoradas = 0
    anterior = {}
    for n, l in enumerate(todas[cab_idx + 1:], start=cab_idx + 2):
        if not l or not any(c not in (None, "") for c in l):
            continue
        if _norm(l[0]).startswith("total"):
            ignoradas += 1
            continue
        if formato == "item":  # tabela dinâmica: repete o pedido/fornecedor/previsão da linha de cima
            if not str(cel(l, "descricao") or "").strip():
                ignoradas += 1
                continue
            l = list(l)
            for campo in GRUPO_TABELA:
                idx = cols.get(campo)
                if idx is None:
                    continue
                if l[idx] in (None, ""):
                    l[idx] = anterior.get(campo)
                else:
                    anterior[campo] = l[idx]
        num = numero_pedido(cel(l, "numero"))
        if not num:
            ignoradas += 1
            continue
        projeto = str(cel(l, "projeto") or "").strip()[:120]
        if _norm(projeto) in SEM_PROJETO:
            projeto = ""
        cab = {"numero": num, "fornecedor": str(cel(l, "fornecedor") or "").strip()[:200],
               "fornecedor_razao": str(cel(l, "fornecedor_razao") or "").strip()[:200],
               "fornecedor_cnpj": str(cel(l, "fornecedor_cnpj") or "").strip()[:20],
               "situacao": str(cel(l, "situacao") or "").strip()[:60],
               "situacao_aprovacao": str(cel(l, "situacao_aprovacao") or "").strip()[:60],
               "etapa": str(cel(l, "etapa") or "").strip()[:60],
               "previsao_entrega": _data(cel(l, "previsao_entrega")),
               "categoria_omie": str(cel(l, "categoria_omie") or "").strip()[:120],
               "projeto": projeto, "comprador": str(cel(l, "comprador") or "").strip()[:120],
               "incluido_em": _data(cel(l, "incluido_em"), True), "aprovado_em": _data(cel(l, "aprovado_em"), True)}
        try:
            if formato == "pedido":
                if num in pedidos:
                    erros.append(f"Linha {n}: pedido {num} repetido.")
                    continue
                cab["valor"] = str(calc.dinheiro(numero(cel(l, "valor_pedido"))))
                cab["itens"] = None
                pedidos[num] = cab
            else:
                item = {"codigo_produto": _codigo(cel(l, "codigo_produto"))[:60],
                        "descricao": str(cel(l, "descricao") or "").strip()[:300],
                        "unidade": str(cel(l, "unidade") or "").strip()[:12],
                        "quantidade": str(calc.quantidade(numero(cel(l, "quantidade")))),
                        "quantidade_recebida": (str(calc.quantidade(numero(cel(l, "quantidade_recebida"))))
                                                if "quantidade_recebida" in cols else ""),
                        "valor_unitario": (str(numero(cel(l, "valor_unitario")))
                                           if cel(l, "valor_unitario") not in (None, "") else ""),
                        "valor": str(calc.dinheiro(numero(cel(l, "valor_item")))),
                        "item_omie": _inteiro(cel(l, "item"))}
                p = pedidos.setdefault(num, {**cab, "itens": [], "valor": "0"})
                for k, v in cab.items():  # campos do pedido vazios numa linha e preenchidos noutra
                    if v and not p.get(k):
                        p[k] = v
                p["itens"].append(item)
                p["valor"] = str(Decimal(p["valor"]) + Decimal(item["valor"]))
        except ValueError as e:
            erros.append(f"Linha {n}: {e}.")
    if ignoradas:
        avisos.append(f"{ignoradas} linha(s) de total ou sem item ignoradas.")
    if not pedidos and not erros:
        erros.append("Nenhum pedido encontrado no arquivo.")
    return {"formato": formato, "empresa": empresa, "pedidos": list(pedidos.values()), "tem_situacao": tem_situacao,
            "erros": erros, "avisos": avisos}


def _alnum(texto):
    return re.sub(r"[^A-Z0-9]", "", calc._texto(texto).upper())


def _sugestao_por_codigo(projeto, contratos):
    """Código do contrato no início do projeto (AB_123456 ↔ AB123456_…) ou mesmos dígitos (J012345 ↔ JP012345_…)."""
    token = _alnum(re.split(r"[_\s]", projeto.strip(), 1)[0])
    candidatos = []
    for c in contratos:
        codigo = _alnum(c.codigo)
        dig_c, dig_p = re.sub(r"\D", "", codigo), re.sub(r"\D", "", token)
        if codigo and (_alnum(projeto).startswith(codigo) or (len(dig_c) >= 5 and dig_c == dig_p)):
            candidatos.append(c)
    return candidatos[0] if len(candidatos) == 1 else None


def vinculos_projetos(organizacao, projetos, contratos_visiveis):
    """{projeto: (contrato ou None, origem)}. origem: salvo, sem_acesso, codigo ou "" (novo, sem sugestão)."""
    visiveis = list(contratos_visiveis)
    ids = {c.pk for c in visiveis}
    salvos = {p.nome: p for p in ProjetoOmie.objects.filter(organizacao=organizacao, nome__in=list(projetos))
              .select_related("contrato")}
    res = OrderedDict()
    for projeto in projetos:
        s = salvos.get(projeto)
        if s is not None:
            res[projeto] = (s.contrato, "salvo" if s.contrato_id is None or s.contrato_id in ids else "sem_acesso")
        else:
            c = _sugestao_por_codigo(projeto, visiveis)
            res[projeto] = (c, "codigo" if c else "")
    return res


def resumo_projetos(dados):
    proj = OrderedDict()
    sem_projeto = {"pedidos": 0, "valor": Decimal("0")}
    for p in dados["pedidos"]:
        alvo = proj.setdefault(p["projeto"], {"pedidos": 0, "valor": Decimal("0")}) if p["projeto"] else sem_projeto
        alvo["pedidos"] += 1
        alvo["valor"] += Decimal(p["valor"])
    return proj, sem_projeto


def empresa_padrao(organizacao, lida=""):
    """Empresa compradora sugerida na prévia: a do título do arquivo (se cadastrada), senão a da última importação,
    senão a única cadastrada. Devolve o nome padronizado ("" se não houver sugestão)."""
    ativas = list(EmpresaCompradora.objects.filter(organizacao=organizacao, ativa=True).values_list("nome", flat=True))
    if lida and empresa_canonica(lida) in ativas:
        return empresa_canonica(lida)
    ultima = ImportacaoOmie.objects.filter(organizacao=organizacao, empresa__in=ativas).first()
    if ultima:
        return ultima.empresa
    return ativas[0] if len(ativas) == 1 else ""


def cadastrar_empresa(organizacao, nome, tipo="propria"):
    """Cadastra (ou reativa) uma empresa compradora com o nome padronizado."""
    nome = empresa_canonica(nome)
    if not nome:
        raise calc.RegraViolada("Informe o nome da empresa compradora.")
    empresa, _ = EmpresaCompradora.objects.get_or_create(organizacao=organizacao, nome=nome, defaults={"tipo": tipo})
    if not empresa.ativa:
        empresa.ativa = True
        empresa.save()
    return empresa


def chave_produto(codigo_produto, descricao):
    return (codigo_produto or _norm(descricao))[:300]


def chave_fornecedor(pedido):
    return (re.sub(r"\D", "", pedido.fornecedor_cnpj or "") or _norm(pedido.fornecedor_razao or pedido.fornecedor))[:300]


def _aware(iso):
    if not iso:
        return None
    dt = datetime.fromisoformat(iso)
    return timezone.make_aware(dt) if timezone.is_naive(dt) else dt


CAMPOS_PEDIDO = ("fornecedor", "fornecedor_razao", "fornecedor_cnpj", "situacao", "situacao_aprovacao", "etapa",
                 "categoria_omie", "comprador")
CAMPOS_ITEM = ("descricao", "codigo_produto", "unidade", "quantidade", "quantidade_recebida", "valor")


SUFIXOS_EMPRESA = r"\b(LTDA|LTD|S ?A|S/A|ME|EPP|EIRELI|SOCIEDADE ANONIMA|LIMITADA)\b"


def empresa_canonica(nome):
    """Nome padronizado da empresa compradora: sem acento, pontuação nem sufixo societário
    ("Praf Industrial Ltda." e "PRAF INDUSTRIAL LTDA" viram "PRAF INDUSTRIAL")."""
    texto = calc._texto(nome).upper()
    texto = re.sub(r"[^A-Z0-9/ ]", " ", texto)
    texto = re.sub(SUFIXOS_EMPRESA, " ", texto)
    return re.sub(r"\s+", " ", texto).strip()[:200]


@transaction.atomic
def gravar_pedidos(organizacao, dados, empresa, contrato_por_projeto, usuario=None, arquivo=""):
    """Grava os pedidos dos projetos ligados a um contrato e registra a importação (tudo ou nada).

    contrato_por_projeto: {projeto: Contrato ou None}; None = não importar. A escolha fica salva.
    Reimportar não duplica (chave: empresa padronizada + número). Itens classificados à mão mantêm a categoria.
    Pedido que não veio no arquivo não é cancelado: só aparece como "ausente no último arquivo".
    Devolve as contagens, com "importacao" = o registro criado.
    """
    if dados["erros"]:
        raise calc.RegraViolada("Corrija os erros da prévia antes de importar.")
    if not isinstance(empresa, EmpresaCompradora):
        nome = empresa_canonica(empresa)
        empresa = EmpresaCompradora.objects.filter(organizacao=organizacao, nome=nome, ativa=True).first()
        if empresa is None:
            raise calc.RegraViolada(f"Empresa compradora \"{nome or '—'}\" não cadastrada. Escolha uma da lista "
                                    "ou peça o cadastro (Cadastros auxiliares › Empresas compradoras).")
    empresa = empresa.nome
    agora = timezone.now()
    cont = {"novos": 0, "atualizados": 0, "iguais": 0, "ignorados": 0, "itens": 0}
    ja_existiam = set(ProjetoOmie.objects.filter(organizacao=organizacao, nome__in=list(contrato_por_projeto))
                      .values_list("nome", flat=True))
    for projeto, contrato in contrato_por_projeto.items():
        vinculo = ProjetoOmie.objects.filter(organizacao=organizacao, nome=projeto).first()
        if vinculo is None:
            ProjetoOmie.objects.create(organizacao=organizacao, nome=projeto, contrato=contrato, atualizado_por=usuario)
        elif vinculo.contrato_id != (contrato.pk if contrato else None):
            vinculo.contrato, vinculo.atualizado_por = contrato, usuario
            vinculo.save()
    tocados, vistos = [], []
    for p in dados["pedidos"]:
        contrato = contrato_por_projeto.get(p["projeto"]) if p["projeto"] else None
        if contrato is None:
            cont["ignorados"] += 1
            continue
        pedido = PedidoCompra.objects.filter(organizacao=organizacao, empresa=empresa, numero=p["numero"]).first()
        novo = pedido is None
        if novo:
            pedido = PedidoCompra(organizacao=organizacao, empresa=empresa, numero=p["numero"])
        antes = None if novo else (pedido.contrato_id, pedido.valor, pedido.previsao_entrega, pedido.projeto_omie,
                                   *(getattr(pedido, c) for c in CAMPOS_PEDIDO))
        pedido.contrato = contrato
        pedido.projeto_omie = p["projeto"]
        pedido.valor = Decimal(p["valor"])
        if p["previsao_entrega"]:
            pedido.previsao_entrega = date.fromisoformat(p["previsao_entrega"])
        for campo in CAMPOS_PEDIDO:
            if p.get(campo) or novo:
                setattr(pedido, campo, p.get(campo, ""))
        pedido.incluido_em = _aware(p["incluido_em"]) or pedido.incluido_em
        pedido.aprovado_em = _aware(p["aprovado_em"]) or pedido.aprovado_em
        depois = (pedido.contrato_id, pedido.valor, pedido.previsao_entrega, pedido.projeto_omie,
                  *(getattr(pedido, c) for c in CAMPOS_PEDIDO))
        novos_itens = _itens(pedido, p, novo)
        cont["itens"] += len(p["itens"] or [1])
        if novo or antes != depois or novos_itens is not None:
            pedido.importado_em = agora
            pedido.save()
            _gravar_itens(pedido, novos_itens)
            tocados.append(pedido.pk)
            cont["novos" if novo else "atualizados"] += 1
        else:
            cont["iguais"] += 1
        vistos.append(pedido.pk)
    cont["classificados"] = reclassificar(organizacao, PedidoCompra.objects.filter(pk__in=tocados))

    # resultado da importação (item 5 da especificação)
    projetos, sem_projeto = resumo_projetos(dados)
    sem_vinculo = [{"projeto": nome, "pedidos": info["pedidos"], "valor": str(info["valor"])}
                   for nome, info in projetos.items() if contrato_por_projeto.get(nome) is None]
    itens_arquivo = ItemPedido.objects.filter(pedido_id__in=vistos)
    divergentes = []
    for pedido in PedidoCompra.objects.filter(pk__in=vistos).prefetch_related("itens"):
        soma = sum((i.valor for i in pedido.itens.all()), Decimal("0"))
        if soma != pedido.valor:
            divergentes.append({"numero": pedido.numero, "valor_pedido": str(pedido.valor), "soma_itens": str(soma)})
    imp = ImportacaoOmie.objects.create(
        organizacao=organizacao, empresa=empresa, quando=agora, usuario=usuario, arquivo=arquivo[:200],
        formato=dados["formato"], pedidos=len(dados["pedidos"]), numeros=[p["numero"] for p in dados["pedidos"]],
        itens=sum(len(p["itens"] or []) for p in dados["pedidos"]),
        sem_projeto=sem_projeto["pedidos"], projetos_novos=len(set(projetos) - ja_existiam),
        projetos_sem_vinculo=len(sem_vinculo),
        itens_classificados=itens_arquivo.filter(pedido_id__in=tocados).exclude(categoria="")
        .exclude(origem_classificacao=Origem.MANUAL).count(),
        itens_pendentes=itens_arquivo.filter(categoria="").count(), divergencias=len(divergentes),
        detalhes={"projetos_novos": sorted(set(projetos) - ja_existiam), "projetos_sem_vinculo": sem_vinculo,
                  "divergencias": divergentes[:200], "avisos": dados.get("avisos", []),
                  "sem_situacao": not dados.get("tem_situacao", True)},
        **{k: cont[k] for k in ("novos", "atualizados", "iguais", "ignorados")})
    cont["importacao"] = imp
    return cont


def _itens(pedido, p, novo):
    """Itens que o pedido deve ter, ou None se nada muda. Classificação manual passa para o mesmo produto."""
    atuais = [] if novo else list(pedido.itens.all())
    if p["itens"] is None:  # exportação por pedido
        if atuais and not all(i.sintetico for i in atuais):
            return None  # já tem os itens reais: só o cabeçalho é atualizado
        descricao = f"Pedido {p['numero']} – {p['fornecedor']} (sem detalhe dos itens)"[:300]
        atual = atuais[0] if atuais else None
        if atual and atual.valor == Decimal(p["valor"]) and atual.descricao == descricao:
            return None
        manter = {c: getattr(atual, c) for c in ("categoria", "grupo", "origem_classificacao", "classificado_por",
                                                 "classificado_em")} if atual else {}
        return [dict(sintetico=True, descricao=descricao, valor=Decimal(p["valor"]), **manter)]
    novos = []
    for item in p["itens"]:
        novos.append(dict(sintetico=False, item_omie=item.get("item_omie"),
                          codigo_produto=item["codigo_produto"], descricao=item["descricao"],
                          unidade=item["unidade"], quantidade=Decimal(item["quantidade"]),
                          quantidade_recebida=Decimal(item["quantidade_recebida"]) if item["quantidade_recebida"] else None,
                          valor_unitario=Decimal(item["valor_unitario"]) if item["valor_unitario"] else None,
                          valor=Decimal(item["valor"])))
    comparar = lambda lst: [tuple(d.get(c) if isinstance(d, dict) else getattr(d, c) for c in CAMPOS_ITEM) for d in lst]
    if atuais and not any(i.sintetico for i in atuais) and comparar(atuais) == comparar(novos):
        return None
    manuais = {chave_produto(i.codigo_produto, i.descricao): i for i in atuais
               if i.origem_classificacao == Origem.MANUAL and not i.sintetico}
    do_pedido = next((i for i in atuais if i.sintetico and i.categoria), None)
    for d in novos:
        m = manuais.get(chave_produto(d["codigo_produto"], d["descricao"]))
        if m:
            d.update(categoria=m.categoria, grupo=m.grupo, origem_classificacao=Origem.MANUAL,
                     classificado_por=m.classificado_por, classificado_em=m.classificado_em)
        elif do_pedido:  # o pedido inteiro já tinha categoria: vale se nenhuma regra reconhecer o item
            d.update(categoria=do_pedido.categoria, origem_classificacao=Origem.PEDIDO)
    return novos


def _gravar_itens(pedido, novos):
    if novos is None:
        return
    pedido.itens.all().delete()
    ItemPedido.objects.bulk_create([ItemPedido(pedido=pedido, ordem=n, **d) for n, d in enumerate(novos)])


# =========================================================================== classificação

def aprendidas(organizacao):
    """{(tipo, chave): (categoria, grupo)} das correções manuais da organização.

    Fornecedor só entra quando todas as correções manuais dos itens dele caíram na mesma categoria: um
    fornecedor que vende de tudo (aço e parafuso, por exemplo) não classifica sozinho os próximos pedidos."""
    cache = {(s.tipo, s.chave): (s.categoria, s.grupo)
             for s in SugestaoCategoria.objects.filter(organizacao=organizacao)}
    por_fornecedor = {}
    for item in (ItemPedido.objects.filter(pedido__organizacao=organizacao, origem_classificacao=Origem.MANUAL)
                 .select_related("pedido")):
        por_fornecedor.setdefault(chave_fornecedor(item.pedido), set()).add(item.categoria)
    for chave in [k for k in cache if k[0] == "fornecedor"]:
        if len(por_fornecedor.get(chave[1], set())) != 1:
            del cache[chave]
    return cache


def automatica(item, cache):
    """(categoria, grupo, origem) de um item não manual. Ordem: mesmo produto corrigido à mão › regra da
    descrição › categoria do pedido sem detalhe › fornecedor corrigido à mão › a classificar."""
    p = item.pedido
    grupo = ""
    if not item.sintetico:
        regra = por_regra(item.descricao, p.projeto_omie)
        grupo = regra[1] if regra else ""
        a = cache.get(("produto", chave_produto(item.codigo_produto, item.descricao)))
        if a:
            return a[0], a[1] or grupo, Origem.APRENDIDA
        if regra and regra[0]:
            return regra[0], grupo, Origem.REGRA
    if item.origem_classificacao == Origem.PEDIDO and item.categoria:
        return item.categoria, grupo or item.grupo, Origem.PEDIDO
    f = cache.get(("fornecedor", chave_fornecedor(p)))
    if f:
        return f[0], grupo, Origem.FORNECEDOR
    return "", grupo, ""


def reclassificar(organizacao, pedidos=None):
    """Aplica a classificação automática aos itens não manuais. Devolve quantos mudaram."""
    cache = aprendidas(organizacao)
    qs = (ItemPedido.objects.filter(pedido__organizacao=organizacao).exclude(origem_classificacao=Origem.MANUAL)
          .select_related("pedido"))
    if pedidos is not None:
        qs = qs.filter(pedido__in=pedidos)
    mudaram = 0
    for item in qs:
        cat, grupo, origem = automatica(item, cache)
        if (cat, grupo, origem) != (item.categoria, item.grupo, item.origem_classificacao):
            item.categoria, item.grupo, item.origem_classificacao = cat, grupo, origem
            item.save()
            mudaram += 1
    return mudaram


def classificar(item, categoria, usuario):
    """Correção manual: vale para o item, é guardada para o produto e o fornecedor e nunca é sobrescrita."""
    if categoria not in Categoria.values:
        raise calc.RegraViolada("Categoria inválida.")
    if item.categoria == categoria and item.origem_classificacao == Origem.MANUAL:
        return False
    if not item.grupo and not item.sintetico:
        regra = por_regra(item.descricao, item.pedido.projeto_omie)
        item.grupo = regra[1] if regra else ""
    item.categoria = categoria
    item.origem_classificacao = Origem.MANUAL
    item.classificado_por = usuario
    item.classificado_em = timezone.now()
    item.save()
    p = item.pedido
    chaves = [("fornecedor", chave_fornecedor(p), "")]
    if not item.sintetico:
        chaves.append(("produto", chave_produto(item.codigo_produto, item.descricao), item.grupo))
    for tipo, chave, grupo in chaves:
        if chave:
            SugestaoCategoria.objects.update_or_create(organizacao=p.organizacao, tipo=tipo, chave=chave,
                                                       defaults={"categoria": categoria, "grupo": grupo})
    return True


def ultima_importacao(organizacao):
    """Última importação do Omie da organização, com quantos dias faz (0 = hoje)."""
    imp = ImportacaoOmie.objects.filter(organizacao=organizacao).select_related("usuario").first()
    if imp is None:
        return None
    return {"imp": imp, "dias": (timezone.localdate() - timezone.localtime(imp.quando).date()).days}
