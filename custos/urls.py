from django.urls import path

from custos import views

urlpatterns = [
    path("itens/", views.itens, name="itens_compra"),
    path("importar-pedidos/", views.importar_pedidos, name="importar_pedidos"),
    path("importar-pedidos/previa/", views.previa_pedidos, name="previa_pedidos"),
    path("contrato/<int:pk>/importar-budget/", views.importar_budget, name="importar_budget"),
    path("contrato/<int:pk>/importar-budget/previa/", views.previa_budget, name="previa_budget"),
]
