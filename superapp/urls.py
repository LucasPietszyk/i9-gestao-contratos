from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from core import views as core_views

admin.site.site_header = "Super App de Contratos · Administração"
admin.site.site_title = "Super App de Contratos"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("entrar/", auth_views.LoginView.as_view(), name="login"),
    path("sair/", auth_views.LogoutView.as_view(), name="logout"),
    path("", core_views.dashboard, name="dashboard"),
    path("contratos/", include("contratos.urls")),
    path("bms/", include("medicoes.urls")),
    path("faturamento/", include("faturamento.urls")),
    path("compras/", include("custos.urls")),
    path("custos/", include("custos.urls_custos")),
]
