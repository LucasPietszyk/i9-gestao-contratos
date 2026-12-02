from django import forms
from django.contrib import admin, messages

from faturamento.models import AlocacaoNF, Lancamento, NotaFiscal, PrevisaoVersao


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


class CongelarForm(forms.ModelForm):
    class Meta:
        model = PrevisaoVersao
        fields = ("organizacao", "nome", "baseline", "motivo")

    def clean(self):
        dados = super().clean()
        org = dados.get("organizacao")
        if org and dados.get("baseline") and PrevisaoVersao.objects.filter(organizacao=org, baseline=True).exists():
            raise forms.ValidationError("Já existe uma baseline. Congele esta como revisão (desmarque baseline).")
        return dados


@admin.register(PrevisaoVersao)
class PrevisaoVersaoAdmin(admin.ModelAdmin):
    """Congelar a previsão atual (baseline ou revisão). Depois de criada, a versão é só consulta (D33)."""
    form = CongelarForm
    list_display = ("nome", "baseline", "criada_em", "criada_por", "motivo")
    list_filter = ("baseline", "organizacao")
    fields = ("organizacao", "nome", "baseline", "motivo")

    def has_change_permission(self, request, obj=None):
        return obj is None and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return False

    def get_readonly_fields(self, request, obj=None):
        return self.fields if obj else ()

    def save_model(self, request, obj, form, change):
        from faturamento import painel
        versao = painel.congelar(obj.organizacao, obj.nome, request.user, obj.motivo, obj.baseline)
        obj.pk, obj.criada_em = versao.pk, versao.criada_em
        messages.success(request, f"Previsão congelada como {versao.nome} ({versao.linhas.count()} linhas).")
