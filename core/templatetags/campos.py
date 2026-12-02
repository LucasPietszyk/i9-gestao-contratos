"""Componentes de formulário reutilizáveis. Uso: {% load campos %}."""
from datetime import date

from django import template
from django.utils import timezone

from core.formularios import MESES

register = template.Library()


@register.inclusion_tag("core/campo_competencia.html")
def campo_competencia(nome="competencia", valor=None, rotulo="Competência da medição", ajuda=None,
                      exemplo=None, obrigatorio=True, anos_antes=3, anos_depois=3):
    """Mês por extenso + ano, em seletores (funciona no Safari, Chrome e Edge). valor: date ou {'mes','ano'}."""
    hoje = timezone.localdate()
    if isinstance(valor, date):
        mes, ano = valor.month, valor.year
    elif isinstance(valor, dict) and valor:
        mes, ano = int(valor["mes"]), int(valor["ano"])
    else:
        mes, ano = hoje.month, hoje.year
    anos = list(range(min(ano, hoje.year) - anos_antes, max(ano, hoje.year) + anos_depois + 1))
    return {"nome": nome, "mes": mes, "ano": ano, "meses": [(i + 1, m.capitalize()) for i, m in enumerate(MESES)],
            "anos": anos, "rotulo": rotulo, "ajuda": ajuda, "exemplo": exemplo, "obrigatorio": obrigatorio}


@register.inclusion_tag("core/ajuda.html")
def ajuda(chave_ou_texto):
    """Ícone ⓘ com a explicação do termo (passar o mouse, clicar ou navegar pelo teclado)."""
    from core.glossario import GLOSSARIO
    return {"texto": GLOSSARIO.get(chave_ou_texto, chave_ou_texto)}
