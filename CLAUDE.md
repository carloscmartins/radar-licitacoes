# Radar de Licitações — contexto do projeto

Projeto de portfólio (engenharia de dados + IA): coleta licitações do PNCP, organiza em camadas medalhão,
responde perguntas sobre editais (RAG) e mostra tudo numa interface web própria.

## Decisões já tomadas
- Banco: **Supabase (plano free)**, Postgres + pgvector. Cuidado com limite de ~500 MB e pausa por inatividade.
- Coleta: **GitHub Actions** 3x/dia (`.github/workflows/coleta.yml`) rodando `coletor.py`.
  Endpoint `/v1/contratacoes/atualizacao` (pega novas + alteradas), modalidades **6, 4 e 8**.
  O PNCP devolve 429 sem Retry-After: manter as pausas e o backoff do coletor (~3-10 s por página).
  Janela: execução das 7h usa `--dias 1` (ontem + hoje); 13h e 19h usam `--dias 0` (só hoje), para
  economizar minutos do Actions (repo privado = 2.000 min/mês; público = ilimitado).
  Carga inicial (uma vez, botão no workflow): `--carga-inicial` via `/contratacoes/proposta`, sem alertas.
  Volume medido: ~9 mil contratações por dia útil (~20 MB/dia).
- Retenção: **60 dias** (`aplicar_retencao` no schema, chamada pelo coletor via RPC). Expira por
  `coalesce(data_encerramento, data_publicacao)`; os agregados vão para `gold_arquivo_uf_modalidade`.
  O coletor usa o mesmo critério para não regravar o que já expirou.
- Alertas só para contratações com proposta ainda aberta; sem repetição (`alertas_enviados`).
  Palavras (env `PALAVRAS` no workflow) focadas em TI/dados, escolhidas por frequência real nos objetos
  (TI/dados ≈ 3% das contratações abertas; "ciência de dados" não aparece em edital). Busca por palavra
  inteira, sem acento, aceitando plural com "s" (`padrao_palavras` no coletor).
- Camadas: `bronze_contratacoes` (JSON cru) → view `silver_contratacoes` → view `gold_resumo_uf_modalidade`.
- Alertas: bot do Telegram filtrando por palavras-chave (env `PALAVRAS`).
- Interface: **Streamlit na VPS própria** (4 GB RAM), em radarlicita.nordicusbot.com.br, atrás do **Caddy do FleetOps** (HTTPS, site aberto desde 03/12/2026),
  via Docker Compose. Lê o banco com o usuário somente leitura `radar_leitura`. Power BI foi descartado.
- LLM: modelos gratuitos do OpenRouter. Embeddings: sentence-transformers (384 dims).

## Estrutura
```
schema.sql          # tabelas e views no Supabase
coletor.py          # PNCP -> bronze + alertas Telegram
coletor_compras.py  # Compras.gov.br -> gold_compras_mensal (aba "O que o governo compra")
.github/workflows/coleta.yml, compras.yml
app/                # Streamlit + Dockerfile + docker-compose + radarlicita.caddy.example + DEPLOY.md
docs/               # glossario.md (jargão + campos do PNCP) e fluxo-licitacao.md (processo de ponta a ponta)
```

## Regras
- Nunca commitar `.env` nem chaves. `service_role` só no coletor / secrets do GitHub; na VPS só `radar_leitura`.
- API do PNCP: conferir parâmetros no Swagger https://pncp.gov.br/api/consulta/swagger-ui/index.html
  (spec em `/api/consulta/v3/api-docs`). Datas vêm em horário de Brasília **sem fuso**.
  PDFs dos editais ficam na API principal: `/api/pncp/v1/orgaos/{cnpj}/compras/{ano}/{seq}/arquivos`.
- RLS ligado em todas as tabelas; o `radar_leitura` só lê por causa das policies do passo 1 do DEPLOY.md.

## Status / próximos passos
- [x] Semana 1: coleta no Supabase (projeto `hwyqyoatxqlzbxtrthfw`, pooler `aws-1-sa-east-1`) +
      GitHub Actions + Telegram. Carga inicial feita em 30/11/2026 (~27 mil abertas). Repo público.
- [x] Agendamento do Actions: em 30/11/2026 não disparava; desde 04/12/2026 o coleta-pncp roda sozinho
      ("Scheduled" às 08:03, 16:04 e 20:14, com atraso de ~1 h sobre o cron). Se voltar a falhar, plano B:
      pg_cron + pg_net no Supabase chamando workflow_dispatch (token fine-grained Actions: write no Vault).
- [ ] coleta-pncp #14 (04/12/2026 16:04) falhou após 1h55 — ver log (suspeita: 429/5xx repetidos do PNCP).
- [x] App Streamlit validado localmente contra o Supabase (usuário `radar_leitura`).
- [x] Deploy na VPS (30/11/2026): https://radarlicita.nordicusbot.com.br (aberto ao público desde 03/12/2026; antes, basic auth).
      Proxy = Caddy do FleetOps (proxy único da VPS, também serve o CrewPass); sites extras em
      `/home/deploy/caddy-sites/*.caddy`. VPS puxa o FleetMobile (privado) com token fine-grained
      de leitura (expira 30/04/2027) — trocar por deploy key.
- [x] Semana 2: RAG **sob demanda** na aba "Pergunte ao edital" (`app/rag.py`) — testado localmente em
      02/12/2026, no ar na VPS em 04/12/2026 (`.env` com DATABASE_URL_RAG + OPENROUTER_API_KEY). Lê só Edital/TR/Projeto Básico (PDF, DOCX, ZIP); e5-small 384d;
      **busca híbrida** (pgvector + full-text português com peso por raridade e bônus de expressão, fusão RRF):
      só embeddings erravam "atestado", "validade da proposta", "prazo de entrega" num edital real.
      Usuário `radar_rag` grava só `edital_chunks`/`edital_indexacao`. LLM: OpenRouter (Gemma 4 31B free + reserva).
- [ ] Aba **"O que o governo compra"** (categoria, região, sazonalidade) — código pronto e testado com
      dados reais de nov/2026 (04/12/2026), falta: rodar schema.sql + passo 1c do DEPLOY, carga histórica
      um ano por vez (workflow `coleta-compras-gov`), deploy do app. Fonte: itens das contratações no
      Compras.gov.br (`coletor_compras.py`, API dadosabertos.compras.gov.br, sem 429, ~15-30 min/mês).
      **Paginação instável**: repete itens (1 item veio 1.725x e inflou PE em R$ 450 bi) e perde outros.
      Por isso 2 passadas por dia (páginas de 400 e 300) + dedup por idCompraItem; workflow = 1 job por mês.
      Consulta DIA A DIA: `dataInclusaoPncpFinal` é EXCLUSIVA e páginas fundas de janela grande levam ~25 s.
      Itens sem código no catálogo: ~90% do valor em 2024, ~10% em 2025, ~0% em 2026 — fora do ranking, com aviso.
      Tudo gravado antes de 05/12/2026 tem duplicatas/faltas: recoletar de 2024-01 em diante.
      Só agregados mês × UF × subcategoria (`gold_compras_mensal`, ~7 mil linhas/mês) + nomes em
      `dim_catalogo_compras`; view `gold_compras_categoria`. Categoria = grupo de material (CATMAT) / divisão
      de serviço (CATSER). `itemCategoriaNome` da API é lixo (tudo "Informática"): não usar. UF vem do
      cadastro de UASGs. Cobertura: só quem usa o Compras.gov.br (federal + adesões), não o Brasil todo.
      Códigos de modalidade do Compras.gov.br ≠ PNCP (pregão 5×6, concorrência 3×4, dispensa 6×8).
- [ ] Aba **"Para quem vender"** (prospecção B2B): "vendo farinha → quem ganha contratos de pão?". Vencedores
      por produto do catálogo (PDM) em `gold_vencedores_produto` (top 5 por produto/mês, ~19 mil linhas/mês,
      ~70-90 MB em 3 anos) + `dim_produto_compras` + `dim_fornecedor`. Cidade/porte/contato via SICAF na hora
      (`/modulo-fornecedor/1_consultarFornecedor`). Consulta ao vivo por produto na API foi testada e é
      inviável (timeout de 2 min). Só materiais; serviços ficam para depois.
- [ ] **PCA (Plano de Contratações Anual)**: o que cada órgão pretende comprar no ano (art. 12, VII, Lei 14.133).
      Fonte: API de consulta do PNCP (`/v1/pca/`, `/v1/pca/atualizacao`, `/v1/pca/usuario`); federais também em
      `modulo-pgc` da API dadosabertos.compras.gov.br. Ideia: alerta "vai sair licitação disso" com as mesmas
      palavras. Testar a API antes (em 03/12/2026 `/v1/pca/atualizacao` deu 500). Plano não obriga a compra
      e municípios pequenos publicam pouco.
- [ ] Servidor MCP com `buscar_licitacoes` e `perguntar_edital`
- [ ] README com diagrama da arquitetura
