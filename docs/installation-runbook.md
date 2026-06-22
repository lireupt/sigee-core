# Guia de Instalação

Este guia descreve uma instalação genérica do SIGEE com Docker Compose. Assume um servidor Linux limpo para produção ou uma máquina local para avaliação.

## Requisitos do Servidor

- Servidor Linux com acesso SSH.
- Docker Engine e plugin Docker Compose.
- Registo DNS público a apontar para o servidor em produção.
- Portas `80` e `443` abertas para HTTP/HTTPS.
- Conta SMTP para email transacional.
- Credenciais Google OAuth se o login com Google estiver ativo.
- Pelo menos 2 CPU cores, 4 GB de RAM e disco persistente para PostgreSQL, media, ficheiros estáticos e certificados.

## Instalação Local com Docker

```bash
cp backend/.env.example backend/.env
docker compose up --build
```

Noutra shell:

```bash
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser
docker compose exec web python manage.py check
```

A stack local expõe:

- Backend: `http://localhost:8000`
- API: `http://localhost:8000/api/`
- Administração: `http://localhost:8000/admin/`

## Instalação em Produção com Docker

Criar a configuração de produção:

```bash
cp deploy/.env.prod.example deploy/.env.prod
```

Editar `deploy/.env.prod` antes da primeira build. No mínimo, definir:

- `DJANGO_SECRET_KEY`
- `DJANGO_JWT_SIGNING_KEY`
- `DJANGO_ALLOWED_HOSTS`
- `DJANGO_CORS_ALLOWED_ORIGINS`
- `DJANGO_CSRF_TRUSTED_ORIGINS`
- `SERVER_NAME`
- `TLS_CERT_NAME`
- `DJANGO_DB_PASSWORD`
- `POSTGRES_PASSWORD`
- `EMAIL_HOST`
- `EMAIL_PORT`
- `EMAIL_HOST_USER`
- `EMAIL_HOST_PASSWORD`
- `DEFAULT_FROM_EMAIL`
- `AUTH_PROVIDER`
- `AUTH_ALLOWED_EMAIL_DOMAINS`
- `SIGEE_SCHOOL_EMAIL_DOMAIN`
- `VITE_API_BASE_URL`
- `VITE_GOOGLE_CLIENT_ID` quando o login com Google estiver ativo

Construir e iniciar:

```bash
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod build
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod up -d
```

O comando do backend de produção executa migrações e `collectstatic` antes de iniciar o Gunicorn.

## Configuração Inicial

Criar o primeiro administrador:

```bash
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod exec backend python manage.py createsuperuser
```

Abrir `/admin` e configurar:

- Perfil da instituição.
- Anos letivos.
- Cursos e requisitos por ano curricular.
- Administradores iniciais da plataforma e perfis operacionais.
- Definições de email e OAuth ao nível do provider fora da aplicação.

## Seed de Demonstração

A seed de desenvolvimento destina-se apenas a uso local/demo e requer `DEBUG=True`:

```bash
docker compose exec web python manage.py seed_dev_operational_data
```

Não executar comandos de seed demo em produção, exceto se a instalação for explicitamente um ambiente demo descartável.

## Lista de Verificação

- `python manage.py check` passa.
- `/admin` carrega por HTTPS em produção.
- `/api/docs/` carrega para inspeção da API.
- O frontend carrega e consegue contactar a API.
- O envio de email funciona.
- As origens de redirect OAuth correspondem ao domínio implantado.
- O volume da base de dados é persistente.
- O volume de media é persistente e tem backups.
- `DEBUG=False` em produção.
- Os segredos não estão em commit no Git.

## Comandos Úteis

```bash
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod ps
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod logs -f backend
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod exec backend python manage.py check
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod exec backend python manage.py migrate
```
