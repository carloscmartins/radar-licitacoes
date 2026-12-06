-- Radar de Licitações — schema medalhão no Supabase (rodar no SQL Editor)
create extension if not exists vector;

-- BRONZE: JSON cru, como veio da API
create table if not exists bronze_contratacoes (
  numero_controle_pncp text primary key,
  payload jsonb not null,
  coletado_em timestamptz default now()
);

-- SILVER: colunas tipadas e limpas
create or replace view silver_contratacoes as
select
  numero_controle_pncp,
  payload->'orgaoEntidade'->>'cnpj'               as orgao_cnpj,
  payload->'orgaoEntidade'->>'razaoSocial'        as orgao_nome,
  payload->'unidadeOrgao'->>'ufSigla'             as uf,
  payload->'unidadeOrgao'->>'municipioNome'       as municipio,
  payload->>'modalidadeNome'                      as modalidade,
  payload->>'objetoCompra'                        as objeto,
  (payload->>'valorTotalEstimado')::numeric       as valor_estimado,
  (payload->>'anoCompra')::int                    as ano_compra,
  (payload->>'sequencialCompra')::int             as sequencial_compra,
  -- o PNCP manda horário de Brasília sem fuso; sem o "at time zone" o Postgres leria como UTC
  (payload->>'dataPublicacaoPncp')::timestamp at time zone 'America/Sao_Paulo'       as data_publicacao,
  (payload->>'dataEncerramentoProposta')::timestamp at time zone 'America/Sao_Paulo' as data_encerramento,
  payload->>'situacaoCompraNome'                  as situacao,
  coletado_em
from bronze_contratacoes;

-- GOLD (arquivo): agregados das contratações que a retenção já apagou da bronze.
-- Sem isso, o histórico semanal sumiria junto com as linhas expiradas.
create table if not exists gold_arquivo_uf_modalidade (
  uf text,
  modalidade text,
  semana timestamptz,
  qtd bigint not null,
  valor_total numeric,
  unique nulls not distinct (uf, modalidade, semana)   -- Postgres 15+
);

-- GOLD: agregados prontos para a interface = o que ainda está na bronze + o arquivo
create or replace view gold_resumo_uf_modalidade as
select uf, modalidade, semana, sum(qtd)::bigint as qtd, sum(valor_total) as valor_total
from (
  select uf, modalidade, date_trunc('week', data_publicacao) as semana,
         count(*) as qtd, sum(valor_estimado) as valor_total
  from silver_contratacoes
  group by 1, 2, 3
  union all
  select uf, modalidade, semana, qtd, valor_total from gold_arquivo_uf_modalidade
) t
group by 1, 2, 3;

-- RAG: trechos de editais + embeddings (somem junto com a contratação na retenção)
-- Indexação SOB DEMANDA: só editais que alguém abriu na aba "Pergunte ao edital" (ver app/rag.py).
create table if not exists edital_chunks (
  id bigserial primary key,
  numero_controle_pncp text references bronze_contratacoes on delete cascade,
  trecho text,
  embedding vector(384)   -- 384 = intfloat/multilingual-e5-small
);
-- idempotente: rodar o schema de novo num banco antigo só acrescenta o que falta
alter table edital_chunks add column if not exists documento text;   -- título do arquivo no PNCP
alter table edital_chunks add column if not exists pagina int;        -- página do PDF (null em DOCX)
-- busca por palavras (full-text em português: "exige" e "exigida" viram o mesmo radical). Os embeddings
-- sozinhos erram termos exatos ("atestado", "validade da proposta"); a busca híbrida junta os dois.
-- A barra vira espaço: o parser do Postgres lê "entrega/prestação" como caminho de arquivo e a palavra
-- "entrega" sumia do índice (achado num edital real). Mudar esta expressão depois exige drop + add da coluna.
alter table edital_chunks add column if not exists busca tsvector
  generated always as (to_tsvector('portuguese', translate(coalesce(trecho, ''), '/\', '  '))) stored;
-- a busca é sempre dentro de UM edital (~centenas de trechos): índice por edital basta, sem HNSW
create index if not exists edital_chunks_numero_idx on edital_chunks (numero_controle_pncp);

-- Registro de quais editais já foram lidos (evita baixar de novo e guarda o motivo de falha)
create table if not exists edital_indexacao (
  numero_controle_pncp text primary key references bronze_contratacoes on delete cascade,
  status text not null check (status in ('ok', 'sem_texto', 'sem_documentos', 'erro')),
  documentos jsonb,       -- [{titulo, tipo, paginas, trechos}] dos arquivos lidos
  n_trechos int not null default 0,
  detalhe text,           -- motivo, quando status <> 'ok'
  indexado_em timestamptz not null default now()
);

-- GOLD (mercado): o que o governo compra, por mês × UF × categoria do catálogo (CATMAT/CATSER).
-- Fonte: itens das contratações no Compras.gov.br (coletor_compras.py). Só agregados: item a item
-- seriam ~180 mil linhas por mês (~7 mil agregadas). Cobre o que passou pelo sistema federal, não o Brasil inteiro.
create table if not exists gold_compras_mensal (
  mes date not null,                         -- 1º dia do mês de inclusão do item no PNCP
  uf text,                                   -- UF da UASG compradora
  tipo char(1) not null check (tipo in ('M', 'S')),   -- material / serviço
  cod_subcategoria int,                      -- classe de material ou grupo de serviço (nome no catálogo)
  itens int not null,
  compras int not null,                      -- contratações distintas com itens nesta linha
  valor_estimado numeric                     -- soma do valor total estimado dos itens
);
create index if not exists gold_compras_mensal_mes_idx on gold_compras_mensal (mes);

-- Nomes do catálogo à parte: repetidos em cada linha mensal, triplicariam o espaço da tabela acima.
-- Material: grupo (categoria) > classe (subcategoria). Serviço: divisão (categoria) > grupo (subcategoria).
create table if not exists dim_catalogo_compras (
  tipo char(1) not null,
  cod_subcategoria int not null,
  subcategoria text,
  cod_categoria int,
  categoria text,
  primary key (tipo, cod_subcategoria)
);

-- GOLD (vencedores): quem ganhou, por mês × categoria (grupo de material / divisão de serviço).
-- Vem do próprio item homologado (codFornecedor + valorTotalResultado). Só os 30 maiores fornecedores
-- por categoria e mês; o resto soma numa linha cnpj = 'DEMAIS' (fornecedores = quantos eram).
-- Sem UF: com ela a tabela não caberia no plano free.
create table if not exists gold_vencedores_mensal (
  mes date not null,
  tipo char(1) not null check (tipo in ('M', 'S')),
  cod_categoria int,                         -- null = item sem categoria no catálogo
  cnpj text not null,                        -- CNPJ/CPF do fornecedor, ou 'DEMAIS'
  fornecedor text,
  fornecedores int not null default 1,
  itens int not null,
  compras int not null,                      -- licitações distintas
  valor_homologado numeric                   -- soma de valorTotalResultado
);
create index if not exists gold_vencedores_mensal_mes_idx on gold_vencedores_mensal (mes);

create or replace view gold_vencedores_categoria as
select v.mes, v.tipo, v.cod_categoria, c.categoria, v.cnpj, v.fornecedor, v.fornecedores,
       v.itens, v.compras, v.valor_homologado
from gold_vencedores_mensal v
left join (select distinct tipo, cod_categoria, categoria from dim_catalogo_compras) c
  using (tipo, cod_categoria);

-- GOLD (vencedores por produto): os 5 maiores fornecedores de cada produto do catálogo (PDM: "PÃO",
-- "MACARRÃO") por mês. Base da aba "Para quem vender": "eu vendo farinha, quem ganha contratos de pão?".
-- Nomes em tabelas à parte (repetidos em cada linha, dobrariam o espaço).
create table if not exists dim_produto_compras (
  cod_pdm int primary key,
  produto text
);
create table if not exists dim_fornecedor (
  cnpj text primary key,
  fornecedor text
);
create table if not exists gold_vencedores_produto (
  mes date not null,
  cod_pdm int not null,
  cnpj text not null,
  itens int not null,
  valor_homologado numeric
);
create index if not exists gold_vencedores_produto_pdm_idx on gold_vencedores_produto (cod_pdm, mes);
create index if not exists gold_vencedores_produto_mes_idx on gold_vencedores_produto (mes);

-- O que a aba "O que o governo compra" lê
create or replace view gold_compras_categoria as
select g.mes, g.uf, g.tipo, d.cod_categoria, d.categoria, g.cod_subcategoria, d.subcategoria,
       g.itens, g.compras, g.valor_estimado
from gold_compras_mensal g
left join dim_catalogo_compras d using (tipo, cod_subcategoria);

-- Controle de alertas já enviados ao Telegram
create table if not exists alertas_enviados (
  numero_controle_pncp text primary key,
  enviado_em timestamptz default now()
);

-- RETENÇÃO: o plano free tem ~500 MB e a coleta traz ~9 mil contratações por dia útil.
-- Expira o que encerrou (ou, sem data de encerramento, foi publicado) há mais de `dias` dias:
-- soma no arquivo da gold e apaga da bronze. O coletor chama via RPC depois de cada gravação
-- e usa o mesmo critério para não regravar contratações já expiradas.
create or replace function aplicar_retencao(dias int default 60)
returns int
language plpgsql
security definer
set search_path = public
as $$
declare
  apagadas int;
begin
  create temp table expirados on commit drop as
  select numero_controle_pncp, uf, modalidade,
         date_trunc('week', data_publicacao) as semana, valor_estimado
  from silver_contratacoes
  where coalesce(data_encerramento, data_publicacao) < now() - make_interval(days => dias);

  insert into gold_arquivo_uf_modalidade as g (uf, modalidade, semana, qtd, valor_total)
  select uf, modalidade, semana, count(*), sum(valor_estimado)
  from expirados
  group by 1, 2, 3
  on conflict (uf, modalidade, semana) do update
    set qtd = g.qtd + excluded.qtd,
        valor_total = coalesce(g.valor_total, 0) + coalesce(excluded.valor_total, 0);

  delete from bronze_contratacoes b using expirados e
  where b.numero_controle_pncp = e.numero_controle_pncp;
  get diagnostics apagadas = row_count;

  delete from alertas_enviados a using expirados e
  where a.numero_controle_pncp = e.numero_controle_pncp;

  return apagadas;
end
$$;
-- o Supabase dá EXECUTE para anon/authenticated por padrão; só o coletor (service_role) pode apagar
revoke execute on function aplicar_retencao(int) from public, anon, authenticated;
grant execute on function aplicar_retencao(int) to service_role;

-- Permissões explícitas: o projeto é criado SEM "Grant API access to new tables automatically",
-- então ninguém (nem a service_role) acessa tabela pela API sem GRANT. anon e authenticated ficam sem nada.
grant usage on schema public to service_role;
grant select, insert, update on bronze_contratacoes to service_role;
grant select, insert         on alertas_enviados    to service_role;
grant select, insert, update, delete on edital_chunks to service_role;   -- RAG (semana 2)
grant usage on sequence edital_chunks_id_seq to service_role;
grant select, insert, update, delete on edital_indexacao to service_role;
grant select on silver_contratacoes, gold_resumo_uf_modalidade, gold_arquivo_uf_modalidade to service_role;
grant select, insert, delete on gold_compras_mensal to service_role;   -- coletor_compras.py troca o mês inteiro
grant select, insert, update on dim_catalogo_compras to service_role;
grant select on gold_compras_categoria to service_role;
grant select, insert, delete on gold_vencedores_mensal to service_role;
grant select on gold_vencedores_categoria to service_role;
grant select, insert, delete on gold_vencedores_produto to service_role;
grant select, insert, update on dim_produto_compras, dim_fornecedor to service_role;

-- Segurança: o Supabase expõe o schema public pela API REST com a chave anon.
-- RLS ligado e sem policy para anon = a API pública não lê nem escreve nada.
-- A service_role (coletor) ignora RLS. As policies de leitura do radar_leitura ficam no
-- passo 1 do app/DEPLOY.md, porque o papel precisa existir antes.
alter table bronze_contratacoes        enable row level security;
alter table gold_arquivo_uf_modalidade enable row level security;
alter table edital_chunks              enable row level security;
alter table edital_indexacao           enable row level security;
alter table alertas_enviados           enable row level security;
alter table gold_compras_mensal        enable row level security;
alter table dim_catalogo_compras       enable row level security;
alter table gold_vencedores_mensal     enable row level security;
alter table gold_vencedores_produto    enable row level security;
alter table dim_produto_compras        enable row level security;
alter table dim_fornecedor             enable row level security;
-- views rodam com as permissões (e a RLS) de quem consulta, não do dono (Postgres 15+)
alter view silver_contratacoes       set (security_invoker = true);
alter view gold_resumo_uf_modalidade set (security_invoker = true);
alter view gold_compras_categoria    set (security_invoker = true);
alter view gold_vencedores_categoria set (security_invoker = true);
