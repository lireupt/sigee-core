# Installation Runbook

This runbook describes a generic SIGEE installation using Docker Compose. It assumes a clean Linux server for production or a local machine for evaluation.

## Server Requirements

- Linux server with SSH access.
- Docker Engine and Docker Compose plugin.
- Public DNS record pointing to the server for production.
- Ports `80` and `443` open for HTTP/HTTPS.
- SMTP account for transactional email.
- Google OAuth credentials if Google login is enabled.
- At least 2 CPU cores, 4 GB RAM, and persistent disk for PostgreSQL, media, static files, and certificates.

## Local Installation With Docker

```bash
cp backend/.env.example backend/.env
docker compose up --build
```

In another shell:

```bash
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser
docker compose exec web python manage.py check
```

The local stack exposes:

- Backend: `http://localhost:8000`
- API: `http://localhost:8000/api/`
- Admin: `http://localhost:8000/admin/`

## Production Installation With Docker

Create production configuration:

```bash
cp deploy/.env.prod.example deploy/.env.prod
```

Edit `deploy/.env.prod` before the first build. At minimum set:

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
- `VITE_GOOGLE_CLIENT_ID` when Google login is enabled

Build and start:

```bash
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod build
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod up -d
```

The production backend command runs migrations and `collectstatic` before Gunicorn starts.

## Initial Configuration

Create the first admin:

```bash
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod exec backend python manage.py createsuperuser
```

Open `/admin` and configure:

- Institution profile.
- School years.
- Courses and curricular year requirements.
- Initial platform administrators and operational roles.
- Email and OAuth settings at provider level outside the application.

## Demonstration Seed

The development seed is intended for local/demo use only and requires `DEBUG=True`:

```bash
docker compose exec web python manage.py seed_dev_operational_data
```

Do not run demo seed commands in production unless the installation is explicitly a disposable demo environment.

## Verification Checklist

- `python manage.py check` passes.
- `/admin` loads over HTTPS in production.
- `/api/docs/` loads for API inspection.
- Frontend loads and can reach the API.
- Email delivery works.
- OAuth redirect origins match the deployed domain.
- Database volume is persistent.
- Media volume is persistent and backed up.
- `DEBUG=False` in production.
- Secrets are not committed to Git.

## Useful Commands

```bash
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod ps
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod logs -f backend
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod exec backend python manage.py check
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod exec backend python manage.py migrate
```
