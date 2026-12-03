"""Gestão de Custos (controladoria): painel só de leitura."""
from django.urls import path

from custos import views

urlpatterns = [
    path("", views.painel_custos, name="painel_custos"),
]
