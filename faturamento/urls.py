from django.urls import path

from faturamento import views

urlpatterns = [
    path("", views.previsao, name="previsao"),
    path("lancar/<int:contrato_pk>/", views.lancar, name="lancar_faturamento"),
    path("excluir/<int:pk>/", views.excluir, name="excluir_lancamento"),
    path("nf/<int:pk>/cancelar/", views.cancelar_nf, name="cancelar_nf"),
    path("nf/<int:pk>/receber/", views.receber, name="receber_nf"),
    path("recebimento/<int:pk>/estornar/", views.estornar_recebimento, name="estornar_recebimento"),
    path("pendencias/", views.pendencias, name="pendencias_faturamento"),
]
