"""Fase 1: grupo de material nas linhas do budget, item do Omie, resultado completo da importação e empresa
compradora com nome padronizado. Tudo aditivo; o antigo campo "grupo" da linha (equipamento) só muda de nome."""
import re
import unicodedata

from django.db import migrations, models

SUFIXOS = r"\b(LTDA|LTD|S ?A|S/A|ME|EPP|EIRELI|SOCIEDADE ANONIMA|LIMITADA)\b"


def canonica(nome):
    texto = unicodedata.normalize("NFKD", str(nome or ""))
    texto = "".join(ch for ch in texto if not unicodedata.combining(ch)).upper()
    texto = re.sub(r"[^A-Z0-9/ ]", " ", texto)
    texto = re.sub(SUFIXOS, " ", texto)
    return re.sub(r"\s+", " ", texto).strip()


def preencher(apps, schema_editor):
    from dominio.classificacao import grupo_do_budget

    LinhaOrcamento = apps.get_model("custos", "LinhaOrcamento")
    for linha in LinhaOrcamento.objects.filter(grupo=""):
        grupo = grupo_do_budget(linha.descricao, linha.categoria)
        if grupo:
            linha.grupo = grupo
            linha.save(update_fields=["grupo"])
    PedidoCompra = apps.get_model("custos", "PedidoCompra")
    ImportacaoOmie = apps.get_model("custos", "ImportacaoOmie")
    for p in PedidoCompra.objects.all():
        nova = canonica(p.empresa)
        if nova and nova != p.empresa and not PedidoCompra.objects.filter(
                organizacao_id=p.organizacao_id, empresa=nova, numero=p.numero).exists():
            p.empresa = nova
            p.save(update_fields=["empresa"])
    for imp in ImportacaoOmie.objects.all():
        nova = canonica(imp.empresa)
        if nova and nova != imp.empresa:
            imp.empresa = nova
            imp.save(update_fields=["empresa"])


class Migration(migrations.Migration):

    dependencies = [
        ("custos", "0001_initial"),
    ]

    operations = [
        migrations.RenameField(model_name="linhaorcamento", old_name="grupo", new_name="equipamento"),
        migrations.AlterField(
            model_name="linhaorcamento", name="equipamento",
            field=models.CharField(blank=True, help_text="Equipamento da planilha do orçamentista (ex.: EQUIPAMENTO 1 – …).",
                                   max_length=200, verbose_name="equipamento")),
        migrations.AddField(
            model_name="linhaorcamento", name="grupo",
            field=models.CharField(blank=True, help_text="Mesmo grupo da classificação das compras; vazio = budget não detalhado por grupo.",
                                   max_length=80, verbose_name="grupo")),
        migrations.AddField(
            model_name="itempedido", name="item_omie",
            field=models.PositiveIntegerField(blank=True, help_text="Sequência do item no pedido, quando o relatório traz a coluna Item.",
                                              null=True, verbose_name="item no pedido (Omie)")),
        migrations.AddField(model_name="importacaoomie", name="sem_projeto",
                            field=models.PositiveIntegerField(default=0, verbose_name="pedidos sem projeto")),
        migrations.AddField(model_name="importacaoomie", name="projetos_novos",
                            field=models.PositiveIntegerField(default=0)),
        migrations.AddField(model_name="importacaoomie", name="projetos_sem_vinculo",
                            field=models.PositiveIntegerField(default=0, verbose_name="projetos sem contrato")),
        migrations.AddField(model_name="importacaoomie", name="itens_classificados",
                            field=models.PositiveIntegerField(default=0, verbose_name="itens classificados automaticamente")),
        migrations.AddField(model_name="importacaoomie", name="itens_pendentes",
                            field=models.PositiveIntegerField(default=0, verbose_name="itens a classificar")),
        migrations.AddField(model_name="importacaoomie", name="divergencias",
                            field=models.PositiveIntegerField(default=0, verbose_name="pedidos com itens que não fecham")),
        migrations.AddField(
            model_name="importacaoomie", name="detalhes",
            field=models.JSONField(blank=True, default=dict,
                                   help_text="Projetos novos e sem contrato, divergências e avisos da leitura.")),
        migrations.RunPython(preencher, migrations.RunPython.noop),
    ]
