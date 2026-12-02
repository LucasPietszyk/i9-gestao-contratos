# CLAUDE.md — instruções para agentes neste repositório

Projeto Django 5.2 do Super App de Gestão de Contratos da I9TMG. Leia `docs/PRD.md`, `docs/DECISIONS.md` e `docs/DATA_MODEL.md` antes de mudar regra de negócio.

## Comandos
- Testes: `python manage.py test` (precisa passar antes de qualquer entrega)
- Regras puras: `python -m unittest dominio.tests`
- Dados de demonstração: `DJANGO_DEBUG=1 python manage.py seed_demo` (somente fictícios). Fora de produção, sempre `DJANGO_DEBUG=1`.
- Migrar banco local: `DJANGO_DEBUG=1 python manage.py migrar_com_backup` (copia o banco para `backups/` antes; os atalhos já usam).
- Teste de concorrência roda só com PostgreSQL (`DATABASE_URL=postgres://...`); no SQLite é pulado.

## Regras invioláveis (PRD)
- Dinheiro sempre `Decimal`, 2 casas, arredondamento meio-para-cima (`dominio.calculos.dinheiro`). Nunca `float` em regra.
- Cálculo novo entra em `dominio/calculos.py` com teste em `dominio/tests.py`; views não calculam.
- Mudança de status do BM só por `medicoes.servicos.transicionar`. Nada de `update()` em BM/itens aprovados.
- Permissão checada no servidor (`core.permissoes.exigir` / `contrato_ou_404`), nunca só escondendo botão.
- Custo e margem só para quem tem `ver_margem` (inclui API JSON e exportações).
- Modelos de negócio herdam `core.models.Auditado` (inclui `update`/`bulk_*` auditados). Exclusões e cadastros de acesso são auditados por sinais em `core/auditoria.py`. `AuditLog` é só inserção.
- NF só para BM liberado. Um BM em andamento por contrato (restrição no banco).
- Projeção de faturamento só pela aba Planejamento (`faturamento.planejamento.salvar`), com histórico; baseline por contrato só pela Diretoria (`painel.congelar_baseline`).
- Painel de faturamento: cálculos só em `faturamento/painel.py`; o frontend consome `finance_ui` conforme `docs/CONTRATO_DADOS_FRONTEND.md`. Versões da previsão são imutáveis.
- Não usar dados reais fora de produção autorizada. Credenciais só em variáveis de ambiente.
- A IA nunca aprova, libera, estorna nem lança valor financeiro sozinha. Nada vai ao Omie sem autorização explícita.
- Não duplicar valor entre BM, faturamento e custos. Faturado ≠ recebido. Pleito não aprovado não entra na receita contratada.

## Convenções
- Textos de ajuda das telas: só em `core/glossario.py`, exibidos com `{% ajuda "chave" %}` (carregar `campos`). Competência: `{% campo_competencia %}`. Campos numéricos: `data-formato="moeda|quantidade|percentual"`.
- Código e telas em português do Brasil. Formatos: `brl`, `pct`, `num`, `num_campo` em `core/templatetags/formatos.py`.
- Campos de digitação aceitam padrão brasileiro: `1.500` = mil e quinhentos; `12,5` = doze e meio.
- Status sempre com texto (não só cor). Azul-marinho I9TMG `#173E56`.
