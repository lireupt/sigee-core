# Development

This document describes the local development workflow for SIGEE.

## Project Structure

```text
backend/   Django API, domain services, management commands, tests
frontend/  Vue 3 application, router, stores, views, frontend tests
deploy/    Production Compose, Nginx template, Certbot wiring
docs/      Generic technical documentation
```

## Backend Setup

```bash
cp backend/.env.example backend/.env
docker compose up --build
```

Run commands inside the backend container:

```bash
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser
docker compose exec web python manage.py check
docker compose exec web pytest
```

Run a focused test module:

```bash
docker compose exec web pytest users/tests/test_institutional_policy.py
```

## Frontend Setup

```bash
nvm use
cd frontend
pnpm install
pnpm run dev
```

Validation:

```bash
pnpm run typecheck
pnpm run test:integrity
pnpm run build
```

## Local URLs

- Frontend: `http://localhost:5173/`
- Backend API: `http://localhost:8000/api/`
- Django admin: `http://localhost:8000/admin/`
- API docs: `http://localhost:8000/api/docs/`

## Demo Data

For local development only:

```bash
docker compose exec web python manage.py seed_dev_operational_data
```

The command requires debug mode and creates deterministic demo users, courses, companies, internships, assignments, and documents.

## Common Docker Commands

```bash
docker compose ps
docker compose logs -f web
docker compose logs -f db
docker compose exec web python manage.py shell
docker compose down
docker compose up -d
```

To rebuild after dependency or Dockerfile changes:

```bash
docker compose up --build
```

## Development Notes

- Keep `.env` files out of Git.
- Prefer focused tests near changed behavior.
- Do not change authentication, JWT/cookie, provider, invitation, or permission behavior without explicit scope.
- Keep institution-specific data in environment variables or demo-only seed data.
