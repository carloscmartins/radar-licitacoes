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
docker run --rm -it caddy:2 caddy hash-password       # senha de acesso ao site, duas vezes
nano ~/caddy-sites/radarlicita.caddy                  # cole o hash no lugar de COLE_O_HASH_AQUI
cd ~/fleetops
docker compose exec caddy caddy validate --config /etc/caddy/Caddyfile
docker compose exec caddy caddy reload   --config /etc/caddy/Caddyfile
```
O Caddy emite o certificado em ~1 minuto. Abra `https://radarlicita.nordicusbot.com.br`
(login `carlos` + a senha do hash).

Pré-requisito: o FleetOps já com o `import /etc/caddy/sites/*.caddy` (commit "Caddy: importa sites
extras da VPS" no repositório FleetMobile) e o Caddy recriado com a pasta montada.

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
| Página carrega mas fica "Connecting" | Proxy sem WebSocket — o Caddy já suporta; confira se não há outro proxy na frente |
