# Operations

This document covers routine operational tasks for a deployed SIGEE instance.

## Service Status

```bash
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod ps
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod logs -f backend
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod logs -f nginx
```

## Migrations

The production backend command runs migrations on startup. To run manually:

```bash
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod exec backend python manage.py migrate
```

Check pending migrations before rollout:

```bash
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod exec backend python manage.py showmigrations
```

## Backups

Back up at minimum:

- PostgreSQL database.
- Media volume.
- `deploy/.env.prod` stored in a secure secret store.
- Certbot certificates if not easily regenerated.

Database dump:

```bash
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod exec db pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB" > sigee-backup.sql
```

Restore into a controlled environment first. Do not test restores directly on production.

## Logs

Application logs:

```bash
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod logs --tail=200 backend
```

Nginx logs:

```bash
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod logs --tail=200 nginx
```

## Version Update

Recommended rollout:

```bash
git pull --ff-only
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod build
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod up -d
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod exec backend python manage.py check
```

Verify:

- Frontend loads.
- API health path or API docs respond.
- Admin login works.
- Emails still send.
- OAuth login still works.

## Certificate Renewal

Use the `certbot` service in `deploy/compose.prod.yml`. Keep ports `80` and `443` reachable and verify Nginx serves the ACME challenge path.

## Troubleshooting

Frontend cannot reach API:

- Check `VITE_API_BASE_URL` was set before frontend build.
- Rebuild the `nginx` image.
- Check CORS and CSRF origins.

Google login fails:

- Check `GOOGLE_CLIENT_ID` and `VITE_GOOGLE_CLIENT_ID`.
- Check authorized origins in the Google Cloud Console.
- Check `AUTH_ALLOWED_EMAIL_DOMAINS`.

502 from Nginx:

- Check backend container health.
- Inspect backend logs.
- Confirm Nginx upstream points to the backend service.

Emails not sent:

- Check SMTP host, port, TLS, username, password, and `DEFAULT_FROM_EMAIL`.
- Check provider rate limits or blocked sender policies.

Database connection errors:

- Confirm `DJANGO_DB_*` and `POSTGRES_*` values match.
- Confirm the `db` service is healthy.
- Check disk space on the database volume.
