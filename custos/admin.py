from django.contrib import admin

from custos.models import (EmpresaCompradora, ImportacaoOmie, ItemPedido, LinhaOrcamento, OrcamentoCompras,
                           PedidoCompra, ProjetoOmie, SugestaoCategoria)


class LinhaInline(admin.TabularInline):
    model = LinhaOrcamento
    extra = 0
    can_delete = False
    fields = ("codigo", "equipamento", "descricao", "categoria", "grupo", "valor")
    readonly_fields = ("codigo", "equipamento", "descricao", "valor")


@admin.register(OrcamentoCompras)
class OrcamentoComprasAdmin(admin.ModelAdmin):
    list_display = ("contrato", "numero", "total_linhas", "total_resumo", "vigente", "criado_em")
    list_filter = ("vigente",)
    readonly_fields = ("total_linhas", "total_resumo", "criado_em", "criado_por")
    inlines = [LinhaInline]


class ItemInline(admin.TabularInline):
    model = ItemPedido
    extra = 0
    can_delete = False
    fields = ("descricao", "quantidade", "valor", "categoria")
    readonly_fields = ("descricao", "quantidade", "valor")


@admin.register(PedidoCompra)
class PedidoCompraAdmin(admin.ModelAdmin):
    list_display = ("numero", "empresa", "contrato", "fornecedor", "valor", "situacao", "situacao_aprovacao",
                    "previsao_entrega")
    list_filter = ("empresa", "situacao_aprovacao", "contrato")
    search_fields = ("numero", "fornecedor", "projeto_omie")
    readonly_fields = [f.name for f in PedidoCompra._meta.fields if f.name != "id"]
    inlines = [ItemInline]


@admin.register(SugestaoCategoria)
class SugestaoCategoriaAdmin(admin.ModelAdmin):
    """Pode ser preenchido à mão: fornecedor (CNPJ só com números) ou produto → categoria sugerida."""
    list_display = ("tipo", "chave", "categoria", "grupo", "atualizado_em")
    list_filter = ("tipo", "categoria")
    search_fields = ("chave",)


@admin.register(ProjetoOmie)
class ProjetoOmieAdmin(admin.ModelAdmin):
    """Projeto do Omie → contrato (vazio = não importar)."""
    list_display = ("nome", "contrato", "atualizado_em", "atualizado_por")
    list_filter = ("contrato",)
    search_fields = ("nome",)
    readonly_fields = ("atualizado_em", "atualizado_por")


@admin.register(ImportacaoOmie)
class ImportacaoOmieAdmin(admin.ModelAdmin):
    list_display = ("quando", "empresa", "usuario", "arquivo", "formato", "pedidos", "novos", "atualizados", "ignorados")
    readonly_fields = [f.name for f in ImportacaoOmie._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(EmpresaCompradora)
class EmpresaCompradoraAdmin(admin.ModelAdmin):
    """Lista fechada das empresas compradoras (I9TMG e empresas de faturamento direto)."""
    list_display = ("nome", "tipo", "ativa", "organizacao")
    list_filter = ("tipo", "ativa")
    search_fields = ("nome",)
