from django.urls import path

from faturamento import views

urlpatterns = [
    path("", views.previsao, name="previsao"),
    path("lancar/<int:contrato_pk>/", views.lancar, name="lancar_faturamento"),
    path("planejamento/<int:contrato_pk>/salvar/", views.planejamento_salvar, name="planejamento_salvar"),
    path("planejamento/<int:contrato_pk>/baseline/", views.planejamento_baseline, name="planejamento_baseline"),
    path("planejamento/<int:contrato_pk>/distribuir/", views.planejamento_distribuir,
         name="planejamento_distribuir"),
    path("nf/<int:pk>/cancelar/", views.cancelar_nf, name="cancelar_nf"),
    path("nf/<int:pk>/receber/", views.receber, name="receber_nf"),
    path("recebimento/<int:pk>/estornar/", views.estornar_recebimento, name="estornar_recebimento"),
    path("pendencias/", views.pendencias, name="pendencias_faturamento"),
]
