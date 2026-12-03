# Modelo de dados (Etapas 1 e 2)

```
Organizacao 1─* PerfilUsuario *─1 User          (perfis: lista de Perfil)
Organizacao 1─* Cliente 1─* Contrato
Contrato 1─1 CondicaoComercial                  (prazo, dias de pagamento, adiantamento, amortização, retenção)
Contrato 1─* ContratoMembro *─1 User            (quem enxerga o contrato)
Contrato 1─* ContratoRevisao 1─* ItemContrato   (EAP; pai/filhos; folhas são mediáveis)
Contrato 1─* BM 1─* BMItem *─1 ItemContrato
BM 1─* BMEvento                                 (cada mudança de status)
BM 0─1 BM (origem)                              (revisão criada por devolução ou estorno)
AuditLog                                        (antes/depois de toda alteração; só inserção)
```

## Campos principais

| Tabela | Campos | Observação |
|---|---|---|
| Contrato | código, título, cliente, pedido de compra, responsável, valor bruto/líquido, custo orçado, status, modelo de BM | modelo de BM: padrão I9TMG, do cliente, ou não usa |
| CondicaoComercial | prazo_dias, dias_pagamento (0=seg … 6=dom), valor_adiantamento, pct_amortizacao, pct_retencao, base_retencao, regra_faturamento_direto, confirmada | premissa obrigatória do contrato |
| ContratoRevisao | número, origem (baseline/aditivo), valor_total, diferenca_comercial, justificativa, aprovada | só uma aprovada (vigente) |
| ItemContrato | código, descrição, unidade, quantidade, preço unitário, valor, critério (quantidade/percentual), vínculo (próprio/direto/misto), pai, nível, ordem | Decimal 15,2 (R$) e 15,4 (quantidade) |
| BM | número, revisão, competência, período, status, desconto_direto, versão, medicao_aprovada, retencao, amortizacao, liquido | valores congelados na aprovação |
| BMItem | medida_atual, valor_atual, medida_aceita, valor_aceito, glosa | anterior = soma dos BMs aprovados de número menor |
| BMEvento | de_status, para_status, usuário, quando, comentário | linha do tempo do BM |
| AuditLog | quando, usuário, tabela, registro, ação, antes, depois, contrato_id, lote, origem | não pode ser alterado nem apagado; `lote` agrupa a operação (requisição ou comando); `origem` diz a tela, o admin ou o comando; ações: criar, alterar, excluir, login, login_falhou, logout |

## Status do BM

`rascunho → revisao → enviado → aprovado | parcial (com glosa) → liberado`
`enviado → devolvido` (abre revisão) · `aprovado | parcial | liberado → estornado` (só o último; abre revisão)

Restrição no banco `bm_um_aberto_por_contrato`: no máximo um BM em rascunho, revisão ou enviado por contrato.
NF (lançamento faturado) só pode ser ligada a BM liberado.

## Cálculo do BM

```
medição            = Σ valor aceito dos itens (ou proposto, antes da aprovação)
retenção           = % retenção × base (medição total ou só itens próprios)
amortização        = mín(% amortização × medição, saldo do adiantamento)
líquido da NF      = medição − desconto direto − retenção − amortização
```

## Faturamento (v1.1)

| Entidade | Campos principais | Regras |
| --- | --- | --- |
| NotaFiscal | contrato, empresa, tipo (bm/adiantamento/outra), número, série, competência, emissão, valor, descontos, recebimento previsto, status, motivo do cancelamento | (empresa, série, número) único quando há número; cancelada não soma; não se apaga |
| AlocacaoNF | NF, BM, bloco, valor | N:M NF × BM; soma = valor da NF; cabe no saldo da empresa no BM liberado |
| PrevisaoVersao | organização, contrato (vazio = carteira), nome, baseline, motivo, criada por/em | imutável; uma baseline da carteira; baselines do contrato B0, B1… (D42) |
| AlteracaoProjecao | contrato, lote, competência, competência relacionada (reprogramação), valor anterior, valor novo, motivo, usuário, data | só inserção; uma linha por mês alterado na aba Planejamento (D43) |
| PrevisaoVersaoLinha | versão, contrato, origem, competência, mês de recebimento, faturamento, recebimento | imutável |
| Contrato.fd_saldo_a_realizar | R$ ou vazio | FD previsto = realizado + este saldo (D32) |
| Recebimento | NF, data, valor, observação, status (válido/estornado), motivo do estorno | Σ válidos ≤ NF − descontos; nunca apagado (D35) |
| BM.data_prevista_faturamento | data ou vazio | move o BM na previsão (D36) |

Painel e contrato de dados com o frontend: `docs/CONTRATO_DADOS_FRONTEND.md`.

## Etapa 4a — compras × budget (app `custos`)

```
Contrato 1─* OrcamentoCompras 1─* LinhaOrcamento     (budget de compras; só uma revisão vigente)
Contrato 1─* PedidoCompra 1─* ItemPedido             (pedidos do Omie; item = unidade de classificação)
Contrato 0─* ProjetoOmie                             (projeto do Omie → contrato; sem contrato = não importar)
Organizacao 1─* SugestaoCategoria                    (correções manuais por produto/fornecedor)
Organizacao 1─* ImportacaoOmie                       (registro de cada importação: última atualização)
Organizacao 1─* EmpresaCompradora                    (lista fechada: I9TMG e empresas de faturamento direto)
Organizacao 1─* Segmento; Cliente 0─1 Segmento; Contrato 0─1 Segmento (o do contrato prevalece)
```

| Tabela | Campos | Observação |
|---|---|---|
| ProjetoOmie | nome, contrato (vazio = não importar), atualizado em/por | único por organização + nome |
| ImportacaoOmie | empresa, quando, usuário, arquivo, formato, contagens (pedidos, novos, atualizados, sem mudança, ignorados, sem projeto, projetos novos, projetos sem contrato, itens classificados, itens a classificar, divergências), números dos pedidos no arquivo, detalhes (JSON: projetos novos e sem contrato, divergências, avisos) | só inserção; os números mostram o pedido que sumiu do último arquivo |
| EmpresaCompradora | nome padronizado, tipo (própria / faturamento direto), ativa | único por organização + nome; pedido sem empresa cadastrada não importa (D67) |
| Segmento | nome, ativo | único por organização + nome; `Contrato.segmento_efetivo` = do contrato, senão do cliente (D66) |
| OrcamentoCompras | número, arquivo, total_linhas, total_resumo, justificativa, vigente | baseline = soma das linhas (D52) |
| LinhaOrcamento | seção, equipamento (título do item na planilha), código, descrição, un, quantidade, peso_kg, categoria, grupo (de material, pelas regras dos itens), valor | criadas em lote (auditadas linha a linha pelo `Auditado`) |
| PedidoCompra | empresa, número, fornecedor (nome, razão, CNPJ), valor, situação, situação da aprovação, etapa, previsão de entrega, categoria do Omie, projeto do Omie, comprador, inclusão, aprovação | chave: organização + empresa + número |
| ItemPedido | sintético, item do Omie, código do produto, descrição, un, quantidade, quantidade recebida, valor unitário, valor, categoria, grupo, origem da classificação, classificado por/em | categoria vazia = a classificar; origem: manual, aprendida, regra, pedido, fornecedor |
| SugestaoCategoria | tipo (produto/fornecedor), chave, categoria, grupo | correção manual reaproveitada; editável no admin |

Categorias: aço, usinagem, componentes, pintura, elétrica e automação, fabricação, engenharia, montagem – mão de obra,
montagem – despesas de campo, içamento, locações, frete, retrabalho/RNC, outros.

## Cálculo compras × budget (`dominio.calculos`)

```
partes do pedido   = itens (categoria, valor) + diferença para o valor do pedido em "a classificar"
comprado           = Σ partes de pedidos com aprovação "Aprovado"
em aprovação       = Σ partes dos demais pedidos (cancelado/reprovado não conta)
saldo a comprar    = budget − comprado − em aprovação   (negativo = acima do budget)
% comprometido     = (comprado + em aprovação) ÷ budget
```

Consolidação (Fase 1, `Consolidado` e `classe_da_compra`, D68/D69): cada compra é classificada por contrato ×
categoria antes de somar contratos — **prevista**, **não prevista** (contrato tem budget, mas não nessa categoria)
ou **sem budget** (contrato sem budget). Saldos e percentuais usam só as previstas. Grupo só é comparável quando
todo o budget da categoria no recorte tem grupo. Faixas do % comprometido em `FAIXAS_CONSUMO` (D64). Fonte única
para telas, JSON e Excel: `custos.painel.custos_ui` (`docs/CONTRATO_DADOS_COMPRAS_CUSTOS.md`).
