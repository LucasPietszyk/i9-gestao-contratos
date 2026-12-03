"""Matriz de permissões (plano, seção 3), aplicada no servidor.

A tela esconde o que o perfil não usa; estas funções recusam o acesso mesmo se alguém
chamar a URL direto. Nenhuma ação de aprovação pode ser executada pela IA.
"""
from django.http import Http404

from core.models import Perfil

P = Perfil

ACOES = {
    "ver_carteira": {P.DIRETORIA, P.GESTOR, P.COMERCIAL, P.FINANCEIRO},
    "editar_contrato": {P.DIRETORIA, P.GESTOR, P.COMERCIAL},
    "importar_eap": {P.DIRETORIA, P.GESTOR, P.COMERCIAL},
    "ver_condicoes": {P.DIRETORIA, P.GESTOR, P.COMERCIAL, P.FINANCEIRO},
    "elaborar_bm": {P.GESTOR, P.PCP, P.OBRA},
    "revisar_bm": {P.DIRETORIA, P.GESTOR},
    "registrar_resposta_cliente": {P.GESTOR},
    "liberar_bm": {P.DIRETORIA, P.GESTOR},
    "estornar_bm": {P.DIRETORIA, P.GESTOR},
    "ver_margem": {P.DIRETORIA, P.GESTOR},
    "administrar": {P.DIRETORIA},
    "ver_previsao": {P.DIRETORIA, P.GESTOR, P.COMERCIAL, P.FINANCEIRO},
    # Compras × budget (D51, D61): só compras, sem receita, custo total ou margem (essas continuam em ver_margem).
    # Controladoria = perfil Financeiro (decisão do Lucas, 03/12/2026).
    "ver_compras": {P.DIRETORIA, P.GESTOR, P.SUPRIMENTOS, P.COMERCIAL, P.FINANCEIRO},
    "gerir_compras": {P.DIRETORIA, P.GESTOR, P.SUPRIMENTOS},  # importar o Omie, classificar, ligar projetos
    "importar_budget": {P.DIRETORIA, P.GESTOR, P.COMERCIAL},  # Suprimentos acompanha, não importa o budget
    "lancar_faturamento": {P.DIRETORIA, P.GESTOR, P.FINANCEIRO},
    "registrar_recebimento": {P.DIRETORIA, P.FINANCEIRO},
    "congelar_baseline": {P.DIRETORIA},  # D42: baseline do contrato (pode ser refeita, com motivo)
}


def perfis(usuario) -> set:
    if not usuario or not usuario.is_authenticated:
        return set()
    perfil = getattr(usuario, "perfil", None)
    return set(perfil.perfis) if perfil else set()


def pode(usuario, acao: str) -> bool:
    if not usuario or not usuario.is_authenticated:
        return False
    if usuario.is_superuser:
        return True
    return bool(perfis(usuario) & {str(p) for p in ACOES[acao]})


def organizacao(usuario):
    perfil = getattr(usuario, "perfil", None)
    return perfil.organizacao if perfil else None


def contratos_visiveis(usuario):
    """Diretoria vê a carteira da organização; os demais só os contratos em que são membros."""
    from contratos.models import Contrato

    if not usuario or not usuario.is_authenticated:
        return Contrato.objects.none()
    if usuario.is_superuser:
        return Contrato.objects.all()
    org = organizacao(usuario)
    if org is None:
        return Contrato.objects.none()
    qs = Contrato.objects.filter(organizacao=org)
    if P.DIRETORIA in perfis(usuario):
        return qs
    return qs.filter(membros__usuario=usuario).distinct()


def contrato_ou_404(usuario, pk):
    """Contrato sem vínculo responde 404: não revela que existe."""
    contrato = contratos_visiveis(usuario).select_related("cliente").filter(pk=pk).first()
    if contrato is None:
        raise Http404("Contrato não encontrado.")
    return contrato


def exigir(usuario, acao: str):
    from django.core.exceptions import PermissionDenied

    if not pode(usuario, acao):
        raise PermissionDenied("Seu perfil não permite esta ação.")
