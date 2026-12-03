"""Formatos brasileiros: R$ 1.234,56 e 12,5%."""
from decimal import Decimal, ROUND_HALF_UP

from django import template

register = template.Library()


def _br(valor, casas=2):
    if valor is None or valor == "":
        return "–"
    valor = Decimal(str(valor)).quantize(Decimal(1).scaleb(-casas), rounding=ROUND_HALF_UP)
    texto = f"{valor:,.{casas}f}"
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


@register.filter
def brl(valor):
    """1234.5 → 1.234,50 (sem símbolo, para tabelas)."""
    return _br(valor, 2)


@register.filter
def brl0(valor):
    return _br(valor, 0)


@register.filter
def rs(valor):
    texto = _br(valor, 2)
    return texto if texto == "–" else f"R$ {texto}"


@register.filter
def num(valor, casas=4):
    """Quantidade sem zeros sobrando: 2,5000 → 2,5."""
    if valor is None or valor == "":
        return "–"
    texto = _br(valor, int(casas))
    if "," in texto:
        texto = texto.rstrip("0").rstrip(",")
    return texto


@register.filter
def pct(valor):
    if valor is None:
        return "–"
    return _br(valor, 1) + "%"


@register.filter
def pct2(valor):
    """Percentual com 2 casas (ex.: 106,25%); "–" sem base."""
    if valor is None:
        return "–"
    return _br(valor, 2) + "%"


@register.filter
def get(dicionario, chave):
    return dicionario.get(chave) if dicionario else None


@register.filter
def sub(a, b):
    return (Decimal(str(a or 0)) - Decimal(str(b or 0)))


DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


@register.filter
def dia_semana(n):
    try:
        return DIAS[int(n)]
    except (ValueError, IndexError, TypeError):
        return n


@register.filter
def get_aba(abas, chave):
    return dict(abas).get(chave, "")


@register.filter
def perfil_rotulo(valor):
    from core.models import Perfil
    try:
        return Perfil(valor).label
    except ValueError:
        return valor


@register.filter
def num_campo(valor, casas=4):
    """Valor para campo de digitação: vírgula decimal, sem separador de milhar (55000 ou 12,5)."""
    if valor is None or valor == "":
        return ""
    texto = f"{Decimal(str(valor)).quantize(Decimal(1).scaleb(-int(casas)), rounding=ROUND_HALF_UP):f}"
    if "." in texto:
        texto = texto.rstrip("0").rstrip(".")
    return texto.replace(".", ",")


@register.filter
def soma(valores):
    return sum((Decimal(str(v or 0)) for v in (valores or [])), Decimal("0"))


@register.filter
def pctx(fracao):
    """0,15 → 15,00%"""
    if fracao in (None, ""):
        return "–"
    v = Decimal(str(fracao)) * 100
    return "–" if v == 0 else _br(v, 2) + "%"


@register.filter
def pctfr(valor, total):
    """valor ÷ total em %, com 2 casas."""
    try:
        t = Decimal(str(total or 0))
        return "–" if not t else _br(Decimal(str(valor or 0)) / t * 100, 2) + "%"
    except Exception:
        return "–"


@register.filter
def pessoa(usuario):
    """Nome para exibir de um usuário (nome completo, senão login); "—" quando não há usuário."""
    if not usuario:
        return "—"
    return usuario.get_full_name() or usuario.username
