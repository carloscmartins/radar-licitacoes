# Deploy da interface do Radar na VPS

A VPS já roda o **FleetOps** e o **CrewPass**. Quem atende as portas 80/443 e emite os certificados
HTTPS é o Caddy do FleetOps (`fleetops-caddy-1`), que importa um arquivo `.caddy` por site da pasta
`/home/deploy/caddy-sites` (fora de qualquer repositório). O radar **não tem proxy próprio**: o container
`radar-licitacoes` entra na rede `fleetops_fleetops` e o Caddy encaminha o domínio para ele.

```
internet ──▶ fleetops-caddy-1 (80/443)
               ├── fleetops.nordicusbot.com.br    ──▶ app:8000
               ├── crewpass.nordicusbot.com.br    ──▶ crewpass-nginx:80   (caddy-sites/crewpass.caddy)
               └── radarlicita.nordicusbot.com.br ──▶ radar-licitacoes:8501 (caddy-sites/radarlicita.caddy)
```

## 1. Usuário somente leitura no Supabase (SQL Editor) — já feito neste projeto
```sql
create role radar_leitura login password 'troque-esta-senha';
grant usage on schema public to radar_leitura;
grant select on all tables in schema public to radar_leitura;
alter default privileges in schema public grant select on tables to radar_leitura;

-- as tabelas têm RLS ligado (schema.sql); sem estas policies o radar_leitura veria 0 linhas
create policy leitura_radar on bronze_contratacoes        for select to radar_leitura using (true);
create policy leitura_radar on gold_arquivo_uf_modalidade for select to radar_leitura using (true);
create policy leitura_radar on edital_chunks              for select to radar_leitura using (true);
```

## 1b. Usuário do RAG (aba "Pergunte ao edital")
Antes, rode o `schema.sql` inteiro de novo no SQL Editor: ele é idempotente e só acrescenta o que falta
(colunas `documento`, `pagina`, `busca` em `edital_chunks` e a tabela `edital_indexacao`).
```sql
create role radar_rag login password 'troque-esta-senha';
grant usage on schema public to radar_rag;
grant select, insert, update, delete on edital_chunks, edital_indexacao to radar_rag;
grant usage on sequence edital_chunks_id_seq to radar_rag;
-- RLS: o radar_rag só enxerga e escreve estas duas tabelas; não lê licitações nem alertas
create policy rag_escreve on edital_chunks    for all to radar_rag using (true) with check (true);
create policy rag_escreve on edital_indexacao for all to radar_rag using (true) with check (true);
create policy leitura_radar on edital_indexacao for select to radar_leitura using (true);
```
No `.env`, acrescente `DATABASE_URL_RAG` (mesmo formato do `DATABASE_URL`, usuário `radar_rag.<ref>`)
e `OPENROUTER_API_KEY` (https://openrouter.ai/keys). Sem a chave a aba funciona, mas mostra só os trechos.

## 1c. Aba "O que o governo compra" (dados do Compras.gov.br)
Rode o `schema.sql` de novo (cria `gold_compras_mensal`, `dim_catalogo_compras` e a view
`gold_compras_categoria`) e depois:
```sql
grant select on gold_compras_mensal, dim_catalogo_compras, gold_compras_categoria to radar_leitura;
create policy leitura_radar on gold_compras_mensal  for select to radar_leitura using (true);
create policy leitura_radar on dim_catalogo_compras for select to radar_leitura using (true);
```
Vencedores por categoria (rode o `schema.sql` de novo antes; cria `gold_vencedores_mensal` e a view):
```sql
grant select on gold_vencedores_mensal, gold_vencedores_categoria to radar_leitura;
create policy leitura_radar on gold_vencedores_mensal for select to radar_leitura using (true);
```
Aba "Para quem vender" (vencedores por produto; rode o `schema.sql` de novo antes):
```sql
grant select on gold_vencedores_produto, dim_produto_compras, dim_fornecedor to radar_leitura;
create policy leitura_radar on gold_vencedores_produto for select to radar_leitura using (true);
create policy leitura_radar on dim_produto_compras    for select to radar_leitura using (true);
create policy leitura_radar on dim_fornecedor         for select to radar_leitura using (true);
```
Carga histórica: rode o workflow **coleta-compras-gov** (Actions → Run workflow) com `de = 2024-01` e
"até" vazio. Cada mês vira um job (4 em paralelo, ~15-30 min cada): ~3-4 h no total. Mês que falhar
pode ser rodado sozinho (de = até = AAAA-MM). Depois ele refaz o mês passado e o atual toda segunda.
Antes de 2025 boa parte do VALOR está em itens sem categoria no catálogo (o app avisa e tira do ranking).

## 2. DNS (Cloudflare, onde está o nordicusbot.com.br)
Registro **A** `radarlicita` → IP da VPS, com **Proxy status: DNS only** (nuvem **cinza**).
Com a nuvem laranja o Caddy não consegue emitir o certificado (erro 525).

## 3. Código e conexão com o banco
```bash
git clone https://github.com/carloscmartins/radar-licitacoes.git ~/radar-licitacoes
cd ~/radar-licitacoes/app
cp .env.example .env
python3 -c "import urllib.parse,getpass; print(urllib.parse.quote(getpass.getpass('senha do radar_leitura: '), safe=''))"
nano .env          # DATABASE_URL com a senha codificada; host aws-0/aws-1 igual ao painel do Supabase
chmod 600 .env
```

## 4. Subir o app
```bash
docker compose up -d --build --remove-orphans
docker compose logs --tail 20 radar
```
`--remove-orphans` apaga o container `app-caddy-1` de versões antigas deste deploy, se existir.

## 5. Publicar o domínio no Caddy do FleetOps
```bash
mkdir -p ~/caddy-sites
cp ~/radar-licitacoes/app/radarlicita.caddy.example ~/caddy-sites/radarlicita.caddy
cd ~/fleetops
docker compose exec caddy caddy validate --config /etc/caddy/Caddyfile
docker compose exec caddy caddy reload   --config /etc/caddy/Caddyfile
```
O Caddy emite o certificado em ~1 minuto. Abra `https://radarlicita.nordicusbot.com.br`.
O site é **aberto** (dados públicos do PNCP). Para exigir login, descomente o `basic_auth` no
`radarlicita.caddy` e cole o hash de `docker run --rm -it caddy:2 caddy hash-password`.
Aberto, qualquer visitante pode mandar ler editais (espaço no Supabase, CPU da VPS, limite do OpenRouter).

Pré-requisito: o FleetOps já com o `import /etc/caddy/sites/*.caddy` (commit "Caddy: importa sites
extras da VPS" no repositório FleetMobile) e o Caddy recriado com a pasta montada.

A primeira build leva alguns minutos: baixa o torch (só CPU) e embute o modelo de embeddings
(~500 MB) na imagem. Confira o disco antes com `df -h /` (precisa de uns 3 GB livres).

## Atualizar depois de mudar o código
```bash
cd ~/radar-licitacoes && git pull
cd app && docker compose up -d --build
```
`.env` e `~/caddy-sites/radarlicita.caddy` ficam fora do git: o `git pull` nunca conflita com eles.

## Problemas comuns
| Sintoma | Causa provável |
|---|---|
| Erro 525 da Cloudflare | Nuvem laranja no registro DNS (passo 2) |
| `Bind for 0.0.0.0:80 failed: port is already allocated` | Versão antiga do compose com Caddy próprio: `git pull` e `up --remove-orphans` |
| `network fleetops_fleetops declared as external, but could not be found` | O FleetOps não está rodando nesta VPS |
| 502 no navegador | Container `radar-licitacoes` parado ou fora da rede `fleetops_fleetops` (`docker network inspect fleetops_fleetops`) |
| "Não consegui ler o banco" + `tenant/user not found` | Host do pooler errado (`aws-0` × `aws-1`) ou usuário sem `.<project_ref>` |
| "Não consegui ler o banco" + `password authentication failed` | Senha errada ou com `@ # / :` sem codificar (passo 3) |
| Aba "Pergunte ao edital" diz que não está configurada | Falta `DATABASE_URL_RAG` no `.env`; depois `docker compose up -d --force-recreate radar` |
| "Não dá para responder: sem texto extraível" | PDF escaneado como imagem (sem OCR por enquanto) |
| Página carrega mas fica "Connecting" | Proxy sem WebSocket — o Caddy já suporta; confira se não há outro proxy na frente |
