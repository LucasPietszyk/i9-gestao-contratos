from django.contrib import admin

from faturamento.models import AlocacaoNF, Lancamento, NotaFiscal


@admin.register(Lancamento)
class LancamentoAdmin(admin.ModelAdmin):
    list_display = ("contrato", "competencia", "tipo", "descricao", "valor_nf", "descontos", "numero_nf", "bm")
    list_filter = ("tipo", "contrato")
    search_fields = ("descricao", "numero_nf", "contrato__codigo")

    def _nf(self, obj):
        return obj is not None and obj.tipo == Lancamento.Tipo.FATURADO

    def has_change_permission(self, request, obj=None):
        return not self._nf(obj) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return not self._nf(obj) and super().has_delete_permission(request, obj)


class AlocacaoInline(admin.TabularInline):
    model = AlocacaoNF
    extra = 0
    can_delete = False
    readonly_fields = ("bm", "bloco", "valor")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(NotaFiscal)
class NotaFiscalAdmin(admin.ModelAdmin):
    """Consulta. Emissão e cancelamento só pelo app (regras de saldo, status do BM e auditoria)."""
    list_display = ("contrato", "empresa", "numero", "competencia", "tipo", "valor", "status")
    list_filter = ("status", "tipo", "empresa", "contrato")
    search_fields = ("numero", "descricao", "contrato__codigo")
    inlines = [AlocacaoInline]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
