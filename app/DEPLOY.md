# Deploy da interface do Radar na VPS

Pré-requisitos: VPS Linux com Docker + Docker Compose, domínio próprio, portas 80 e 443 liberadas.

## 1. Usuário somente leitura no Supabase (SQL Editor)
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

## 2. DNS
No painel do seu domínio, crie um registro **A**: `radar` → IP da VPS.
Confira com `ping radar.seudominio.com.br` antes de seguir (pode levar alguns minutos).

## 3. Enviar os arquivos para a VPS
```bash
scp -r app/ usuario@IP_DA_VPS:~/radar-app
ssh usuario@IP_DA_VPS
cd ~/radar-app
```

## 4. Configurar a conexão
```bash
cp .env.example .env
nano .env    # cole a connection string do Session pooler com usuário radar_leitura.<ref>
```
A string fica em Supabase → botão **Connect** → *Session pooler*. Troque o usuário `postgres.<ref>` por `radar_leitura.<ref>` e a senha pela do passo 1.

## 5. Senha de acesso ao app
```bash
docker run --rm caddy:2 caddy hash-password --plaintext 'SUA_SENHA_DE_ACESSO'
```
Copie o hash (começa com `$2a$`) e cole no `Caddyfile` no lugar de `COLE_O_HASH_AQUI`.
Troque também `radar.seudominio.com.br` pelo seu subdomínio.

## 6. Subir
```bash
docker compose up -d --build
docker compose logs -f
```
O Caddy emite o certificado HTTPS sozinho no primeiro acesso. Abra `https://radar.seudominio.com.br`.

## Firewall (recomendado)
```bash
sudo ufw allow 22,80,443/tcp && sudo ufw enable
```

## Atualizar depois de mudar o código
```bash
docker compose up -d --build radar
```

## Problemas comuns
| Sintoma | Causa provável |
|---|---|
| Caddy não emite certificado | DNS ainda não propagou ou porta 80/443 fechada |
| "Não consegui ler o banco" | Usuário sem `.<project_ref>` no pooler, senha errada ou grants faltando |
| "permission denied for view" | Rode o passo 1 de novo depois de criar as views |
| Página carrega mas fica "Connecting" | Proxy sem WebSocket — o Caddy já suporta; confira se não há outro proxy na frente |
