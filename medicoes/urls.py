from django.urls import path

from medicoes import views

urlpatterns = [
    path("", views.lista, name="bms"),
    path("novo/<int:contrato_pk>/", views.novo, name="bm_novo"),
    path("<int:pk>/", views.detalhe, name="bm"),
    path("<int:pk>/salvar/", views.salvar, name="bm_salvar"),
    path("<int:pk>/acao/", views.acao, name="bm_acao"),
    path("<int:pk>/nf/", views.registrar_nf, name="bm_nf"),
    path("<int:pk>/datas/", views.datas, name="bm_datas"),
    path("<int:pk>/xlsx/", views.exportar_xlsx, name="bm_xlsx"),
    path("<int:pk>/imprimir/", views.imprimir, name="bm_imprimir"),
    path("<int:pk>/planilha-de-campo/", views.planilha, name="bm_planilha"),
    path("logo/<int:empresa_pk>/", views.logo, name="logo_empresa"),
]
