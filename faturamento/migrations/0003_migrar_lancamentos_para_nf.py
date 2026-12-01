"""Converte cada lançamento "faturado" em NotaFiscal (+ alocação no BM, quando houver), sem mudar valores.

Mesmo número de NF na mesma empresa = a mesma NF cobrindo mais de um BM: os valores somam e cada BM recebe
sua alocação. O lançamento antigo fica como histórico, apontando para a NF criada. Reversível.
"""
import uuid

from django.db import migrations


def _texto(v):
    return None if v is None else str(v)


def migrar(apps, schema_editor):
    Lancamento = apps.get_model("faturamento", "Lancamento")
    NotaFiscal = apps.get_model("faturamento", "NotaFiscal")
    AlocacaoNF = apps.get_model("faturamento", "AlocacaoNF")
    Bloco = apps.get_model("contratos", "BlocoFaturamento")
    AuditLog = apps.get_model("core", "AuditLog")
    lote = uuid.uuid4()
    for l in Lancamento.objects.filter(tipo="faturado", nota_fiscal__isnull=True).order_by("id"):
        proprios = list(Bloco.objects.filter(contrato_id=l.contrato_id, tipo="proprio").order_by("ordem", "id"))
        bloco = l.bloco if (l.bloco_id and l.bloco.tipo == "proprio") else (proprios[0] if proprios else None)
        empresa_id = bloco.empresa_id if bloco else None
        nf = None
        if l.numero_nf:
            nf = NotaFiscal.objects.filter(empresa_id=empresa_id, serie="", numero=l.numero_nf).first()
        if nf is None:
            tipo = "bm" if l.bm_id else ("adiantamento" if "adiantamento" in l.descricao.lower() else "outra")
            nf = NotaFiscal.objects.create(
                contrato_id=l.contrato_id, empresa_id=empresa_id, tipo=tipo, numero=l.numero_nf,
                competencia=l.competencia, data_emissao=l.data_nf, valor=l.valor_nf, descontos=l.descontos,
                obs_descontos=l.obs_descontos, data_recebimento=l.recebido_em or l.data_recebimento,
                descricao=l.descricao)
            acao = "criar"
        else:  # mesma NF lançada para outro BM: soma
            nf.valor += l.valor_nf
            nf.descontos += l.descontos
            nf.save()
            acao = "alterar"
        if l.bm_id and bloco and l.valor_nf > 0:
            aloc, criada = AlocacaoNF.objects.get_or_create(nf=nf, bm_id=l.bm_id, bloco=bloco,
                                                            defaults={"valor": l.valor_nf})
            if not criada:
                aloc.valor += l.valor_nf
                aloc.save()
        l.nota_fiscal = nf
        l.save(update_fields=["nota_fiscal"])
        AuditLog.objects.create(
            tabela="nota fiscal", registro=str(nf.pk), acao=acao, contrato_id=l.contrato_id, lote=lote,
            origem=f"migração faturamento 0003 (lançamento {l.pk})",
            depois={"numero": nf.numero, "valor": _texto(nf.valor), "descontos": _texto(nf.descontos),
                    "bm": l.bm_id, "competencia": nf.competencia.isoformat()})


def desfazer(apps, schema_editor):
    Lancamento = apps.get_model("faturamento", "Lancamento")
    NotaFiscal = apps.get_model("faturamento", "NotaFiscal")
    AlocacaoNF = apps.get_model("faturamento", "AlocacaoNF")
    ids = set(Lancamento.objects.exclude(nota_fiscal=None).values_list("nota_fiscal_id", flat=True))
    Lancamento.objects.filter(nota_fiscal_id__in=ids).update(nota_fiscal=None)
    AlocacaoNF.objects.filter(nf_id__in=ids).delete()
    NotaFiscal.objects.filter(pk__in=ids).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("faturamento", "0002_notas_fiscais"),
        ("core", "0002_auditoria_lote_origem"),
        ("medicoes", "0004_um_bm_aberto_por_contrato"),
    ]
    operations = [migrations.RunPython(migrar, desfazer)]
