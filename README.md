# SIGEE

SIGEE is a generic internship management platform for schools, training providers, companies, and students. It centralizes the operational lifecycle of internships: institutional configuration, school years, courses, students, companies, internship offers, assignments, daily follow-up, documents, notifications, and final evaluation.

The project is designed to be configured per institution through environment variables and persisted institutional settings. The default configuration uses neutral demo values such as `escola.example` and `sigee.example`.

## Main Features

- Institutional configuration for name, domain, branding, support contacts, and public URLs.
- School-year management with active/planned/closed states.
- Role-based workflows for students, course directors, super directors, companies, company tutors, and platform admins.
- Invite-based onboarding for school users and companies.
- Company catalog, course authorization, internship offers, applications, and assignments.
- Daily logs, evidence, document templates, operational follow-up, and final evaluation.
- Audit events, notifications, throttling, account lockout for password endpoints, and production security settings.

## Architecture

- Backend API: Django, Django REST Framework, PostgreSQL, SimpleJWT, django-allauth, dj-rest-auth.
- Frontend: Vue 3, Vite, Vue Router, TypeScript, Nuxt UI for Vue, Vitest.
- Runtime: Docker Compose for local development and production deployment.
- Production edge: Nginx, Gunicorn, Certbot/Let's Encrypt, Redis for shared cache.

## Requirements

- Docker and Docker Compose.
- Node.js `>=22.12.0`.
- pnpm `10.32.1`.
- A PostgreSQL-compatible database, provided by Compose by default.
- SMTP credentials for email delivery.
- Google OAuth credentials if `AUTH_PROVIDER=google`.

## Quick Start

Backend:

```bash
cp backend/.env.example backend/.env
docker compose up --build
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser
docker compose exec web python manage.py check
```

Frontend:

```bash
nvm use
cd frontend
pnpm install
pnpm run dev
```

Default local URLs:

- Backend API: `http://localhost:8000/api/`
- Django admin: `http://localhost:8000/admin/`
- API docs: `http://localhost:8000/api/docs/`
- Frontend: `http://localhost:5173/`

## Validation

```bash
docker compose exec web python manage.py check
docker compose exec web pytest

cd frontend
pnpm run typecheck
pnpm run test:integrity
pnpm run build
```

## Documentation

- [Installation Runbook](docs/installation-runbook.md)
- [Configuration](docs/configuration.md)
- [Authentication](docs/authentication.md)
- [Development](docs/development.md)
- [Operations](docs/operations.md)
- [Repository Extraction](docs/repository-extraction.md)

## Security Notes

Production deployments must use `DEBUG=false`, strong secret keys, strict allowed hosts/CORS/CSRF origins, HTTPS, secure cookies, HSTS, private media storage, and SMTP/OAuth credentials supplied outside Git.

Do not commit `.env` files, generated builds, media uploads, database dumps, thesis material, institutional deployment notes, or private academic documents.
