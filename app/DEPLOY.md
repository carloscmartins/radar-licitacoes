# Deploy da interface do Radar na VPS

Pré-requisitos: VPS Linux (Ubuntu/Debian) com acesso SSH, domínio próprio, portas 80 e 443 livres.
Tudo abaixo roda **na VPS**, exceto o passo 1 (Supabase) e o passo 3 (painel do domínio).

## 0. Conferir a VPS
```bash
docker --version && docker compose version     # se faltar, instale: curl -fsSL https://get.docker.com | sudo sh
sudo ss -tlnp | grep -E ':80 |:443 '            # NÃO deve listar nada
```
Se o segundo comando listar algum programa (nginx, apache, outro caddy, traefik), **pare aqui**:
o Caddy deste projeto não consegue subir com as portas ocupadas, e o deploy precisa ser adaptado
para usar o proxy que já existe.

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

## 2. Baixar o código
```bash
git clone https://github.com/carloscmartins/radar-licitacoes.git ~/radar-licitacoes
cd ~/radar-licitacoes/app
```

## 3. DNS (Cloudflare, onde está o nordicusbot.com.br)
Cloudflare → `nordicusbot.com.br` → **DNS** → **Add record**:
- Type **A**, Name **`radarlicita`**, IPv4 = IP da VPS
- Proxy status: **DNS only** (nuvem **cinza**). Com a nuvem laranja, o Caddy não consegue emitir o certificado.

Confira antes de seguir (pode levar alguns minutos): `ping radarlicita.nordicusbot.com.br` deve responder com o IP da VPS.

## 4. Conexão com o banco (`.env`)
```bash
cp .env.example .env
python3 -c "import urllib.parse,getpass; print(urllib.parse.quote(getpass.getpass('senha do radar_leitura: '), safe=''))"
nano .env
chmod 600 .env
```
O comando `python3` imprime a senha **codificada** (`@` vira `%40` etc.). No `nano`, deixe a linha assim,
trocando `SEU_PROJECT_REF`, `SUA_SENHA` (pela versão codificada) e o host (`aws-0` ou `aws-1`, igual ao
painel do Supabase → Connect → Direct → Session pooler):
```
DATABASE_URL=postgresql://radar_leitura.SEU_PROJECT_REF:SUA_SENHA@aws-1-sa-east-1.pooler.supabase.com:5432/postgres
```
Salvar no nano: `Ctrl+O`, `Enter`, `Ctrl+X`.

## 5. Domínio e senha de acesso ao app (`Caddyfile`)
```bash
cp Caddyfile.example Caddyfile
docker run --rm -it caddy:2 caddy hash-password     # digite a senha de acesso duas vezes
nano Caddyfile
```
Copie o hash (começa com `$2a$`) para o lugar de `COLE_O_HASH_AQUI`. O domínio já vem preenchido
(`radarlicita.nordicusbot.com.br`); o usuário de login é `carlos` (pode trocar no arquivo).

## 6. Subir
```bash
docker compose up -d --build
docker compose logs -f          # Ctrl+C sai dos logs, o app continua rodando
```
O Caddy emite o certificado HTTPS sozinho no primeiro acesso. Abra `https://radarlicita.nordicusbot.com.br`.

## Firewall (recomendado)
```bash
sudo ufw allow OpenSSH && sudo ufw allow 80,443/tcp && sudo ufw enable
```
Libere o SSH **antes** do `enable`, ou você perde o acesso à VPS.

## Atualizar depois de mudar o código
```bash
cd ~/radar-licitacoes && git pull
cd app && docker compose up -d --build radar
```
`.env` e `Caddyfile` ficam fora do git, então o `git pull` nunca conflita com eles.

## Problemas comuns
| Sintoma | Causa provável |
|---|---|
| Caddy não emite certificado | DNS ainda não propagou, porta 80/443 fechada, ou proxy laranja da Cloudflare ligado |
| `bind: address already in use` | Outro programa usa a porta 80/443 (ver passo 0) |
| "Não consegui ler o banco" + `tenant/user not found` | Host do pooler errado (`aws-0` × `aws-1`) ou usuário sem `.<project_ref>` |
| "Não consegui ler o banco" + `password authentication failed` | Senha errada ou com `@ # / :` sem codificar (passo 4) |
| "permission denied for view" | Rode o passo 1 de novo depois de criar as views |
| Página carrega mas fica "Connecting" | Proxy sem WebSocket — o Caddy já suporta; confira se não há outro proxy na frente |
