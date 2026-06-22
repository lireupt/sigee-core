# Deploy em produção (resumo)

> Para um servidor limpo (de `apt update` ao primeiro `platform_admin`, com Docker, firewall, sparse checkout, `.env.prod`, Let's Encrypt e backups), seguir o documento completo:
>
> **`docs/production_deployment_runbook.md`**

Este ficheiro é apenas uma cábula curta para operações já familiares com a stack.

## Arquitetura

Nginx (SPA + proxy + TLS) → Django + Gunicorn → PostgreSQL. Tudo em `deploy/compose.prod.yml`.

## Caminho operacional no servidor

```
/home/deploy/apps/sigee/Code
```

Todos os comandos `docker compose` correm a partir desse diretório.

## Variáveis

```bash
cp deploy/.env.prod.example deploy/.env.prod
nano deploy/.env.prod
```

Mínimo a ajustar:

- `DJANGO_SECRET_KEY`, `DJANGO_JWT_SIGNING_KEY` (segredos fortes)
- `DJANGO_ALLOWED_HOSTS`, `DJANGO_CORS_ALLOWED_ORIGINS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `DJANGO_SITE_DOMAIN`
- Credenciais BD (`DJANGO_DB_*` = `POSTGRES_*`)
- SMTP / Google se aplicável
- `VITE_API_BASE_URL=https://<DOMAIN>` e `VITE_GOOGLE_CLIENT_ID` (lidos no build do frontend)

## Construir e subir

> A flag `--env-file deploy/.env.prod` é obrigatória no `build`/`up` para o Compose conseguir injetar `VITE_*` nos argumentos de build do frontend.

```bash
docker compose --env-file deploy/.env.prod -f deploy/compose.prod.yml build
docker compose --env-file deploy/.env.prod -f deploy/compose.prod.yml up -d
```

O backend faz `migrate` e `collectstatic` antes de subir o Gunicorn. O frontend é construído dentro da imagem `nginx` (multi-stage Node 22 + pnpm + Vite).

## TLS (Let's Encrypt)

A stack já inclui o serviço `certbot` com volumes em `deploy/certbot/{www,conf}`. Para a primeira emissão, usar o config de bootstrap:

```bash
cp deploy/nginx/default.bootstrap.conf.template deploy/nginx/default.conf.template
docker compose --env-file deploy/.env.prod -f deploy/compose.prod.yml up -d nginx

docker compose -f deploy/compose.prod.yml run --rm certbot certonly \
  --webroot -w /var/www/certbot \
  -d <DOMAIN_PRINCIPAL> \
  --email <ADMIN_EMAIL> --agree-tos --no-eff-email

git checkout -- deploy/nginx/default.conf.template
docker compose -f deploy/compose.prod.yml restart nginx
```

Configurar em `deploy/.env.prod`:

```env
SERVER_NAME=www.example-school.pt example-school.pt
TLS_CERT_NAME=www.example-school.pt
```

O Compose monta `deploy/nginx/default.conf.template` em `/etc/nginx/templates/default.conf.template`; o entrypoint oficial do Nginx gera `/etc/nginx/conf.d/default.conf` com `envsubst`. Não fazer `sed` manual.

Renovação (cron):

```cron
0 3 * * * cd /home/deploy/apps/sigee/Code && docker compose -f deploy/compose.prod.yml run --rm certbot renew --webroot -w /var/www/certbot && docker compose -f deploy/compose.prod.yml restart nginx >> /home/deploy/apps/sigee/Code/logs/certbot-renew.log 2>&1
```

## Primeiros passos

```bash
docker compose -f deploy/compose.prod.yml exec backend python manage.py createsuperuser
```

Promover o utilizador a `platform_admin` — comando shell completo na secção 17 do runbook.

Registos:

```bash
docker compose -f deploy/compose.prod.yml logs -f backend
docker compose -f deploy/compose.prod.yml logs -f nginx
```

## Atualizar versão

Sparse checkout — o `git pull` corre na raiz `sigee/`, **não** em `Code/`:

```bash
cd /home/deploy/apps/sigee && git pull origin develop
cd /home/deploy/apps/sigee/Code
docker compose --env-file deploy/.env.prod -f deploy/compose.prod.yml build
docker compose --env-file deploy/.env.prod -f deploy/compose.prod.yml up -d
```

## Cópias de Segurança

Script: `deploy/backup_db.sh` — `pg_dump` para `/opt/backups/postgres/`, retenção 7 dias, sync opcional para `gdrive:` via `rclone`.

Cron diário (como `deploy`):

```cron
0 2 * * * REPO_DIR=/home/deploy/apps/sigee/Code /home/deploy/apps/sigee/Code/deploy/backup_db.sh >> /home/deploy/apps/sigee/Code/logs/backup_db.log 2>&1
```

> ⚠️ **Volumes contêm os dados reais.** O Postgres vive no volume `postgres_data`. **Nunca** correr `docker compose down -v` em produção sem um backup recente verificado — `-v` apaga os volumes.

> ⚠️ Se `rclone config` correr como `root`, o cron tem de correr como `root` (`sudo crontab -e`); se correr como `deploy`, o cron tem de ser do `deploy`.
