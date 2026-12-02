"""Leitura de campos de formulário que precisam funcionar em qualquer navegador (BUG-001).

Competência chega de três jeitos e todos viram date(ano, mês, 1):
  - <nome>_mes + <nome>_ano  (seletores do componente {% campo_competencia %}, padrão atual)
  - <nome> = "AAAA-MM"       (input type=month, Chrome/Edge, e links antigos)
  - <nome> = "MM/AAAA"       (digitado à mão, ex.: Safari mostrava o campo como texto)
"""
import re
from datetime import date

MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
         "novembro", "dezembro"]


def competencia(dados, nome="competencia", padrao=None):
    mes, ano = dados.get(f"{nome}_mes"), dados.get(f"{nome}_ano")
    texto = (dados.get(nome) or "").strip()
    try:
        if mes and ano:
            return date(int(ano), int(mes), 1)
        if m := re.fullmatch(r"(\d{4})-(\d{1,2})(?:-\d{1,2})?", texto):
            return date(int(m[1]), int(m[2]), 1)
        if m := re.fullmatch(r"(\d{1,2})[/.-](\d{4})", texto):
            return date(int(m[2]), int(m[1]), 1)
    except ValueError:
        pass
    return padrao


def competencia_no_form(dados, nome="competencia"):
    """Valores para devolver ao formulário quando há erro (o preenchimento não se perde)."""
    c = competencia(dados, nome)
    return {"mes": c.month, "ano": c.year} if c else None
