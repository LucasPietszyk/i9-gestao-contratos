from django.urls import path

from faturamento import views

urlpatterns = [
    path("", views.previsao, name="previsao"),
    path("lancar/<int:contrato_pk>/", views.lancar, name="lancar_faturamento"),
    path("excluir/<int:pk>/", views.excluir, name="excluir_lancamento"),
    path("nf/<int:pk>/cancelar/", views.cancelar_nf, name="cancelar_nf"),
]
