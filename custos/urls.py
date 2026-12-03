"""Gestão de Compras (operação). A Gestão de Custos (consulta) fica em custos/urls_custos.py."""
from django.urls import path

from custos import views

urlpatterns = [
    path("", views.inicio, name="gestao_compras"),
    path("importacoes/", views.importacoes, name="importar_pedidos"),
    path("importacoes/previa/", views.previa_pedidos, name="previa_pedidos"),
    path("importacoes/<int:pk>/", views.resultado_importacao, name="resultado_importacao"),
    path("budgets/", views.budgets, name="budgets_compras"),
    path("budgets/<int:pk>/importar/", views.importar_budget, name="importar_budget"),
    path("budgets/<int:pk>/importar/previa/", views.previa_budget, name="previa_budget"),
    path("itens/", views.itens, name="itens_compra"),
    path("projetos/", views.projetos, name="projetos_omie"),
]
