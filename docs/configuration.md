# Configuration

SIGEE is configured through environment variables and persisted institution data. Environment variables are the deployment baseline; persisted settings are used for public institution fields that administrators can edit after installation.

## Institution Variables

Common `SIGEE_*` variables:

- `SIGEE_PRODUCT_NAME`: product name. Default: `SIGEE`.
- `SIGEE_PLATFORM_NAME`: platform display name.
- `SIGEE_INSTITUTION_NAME`: institution name.
- `SIGEE_INSTITUTION_SHORT_NAME`: short name.
- `SIGEE_SCHOOL_EMAIL_DOMAIN`: institutional email domain, for example `escola.example`.
- `SIGEE_PUBLIC_DOMAIN`: public web domain, for example `sigee.example`.
- `SIGEE_COUNTRY`: country code.
- `SIGEE_LANGUAGE`: locale.
- `SIGEE_TIMEZONE`: Django timezone.
- `SIGEE_SUPPORT_EMAIL`: public support email.
- `SIGEE_PRIVACY_POLICY_URL`: public privacy policy URL.
- `SIGEE_TERMS_URL`: public terms URL.
- `SIGEE_STUDENT_EMAIL_TEMPLATE`: student email format, for example `a{process_number}@escola.example`.
- `SIGEE_STUDENT_EMAIL_REGEX`: regex used to identify student emails.
- `SIGEE_DIRECTOR_EMAIL_REGEX`: regex used to identify director emails.
- `SIGEE_TECHNICIAN_EMAIL_REGEX`: regex used to identify technician emails.
- `SIGEE_API_TITLE`: API documentation title.

## Domain And Email Policy

Set:

```env
SIGEE_SCHOOL_EMAIL_DOMAIN=escola.example
AUTH_ALLOWED_EMAIL_DOMAINS=escola.example
SIGEE_STUDENT_EMAIL_TEMPLATE=a{process_number}@escola.example
SIGEE_STUDENT_EMAIL_REGEX=^a(?P<process_number>\d+)@escola\.example$
SIGEE_DIRECTOR_EMAIL_REGEX=^[a-z]+(?:\.[a-z]+)+@escola\.example$
SIGEE_TECHNICIAN_EMAIL_REGEX=^[a-z]+(?:-[a-z]+)+@escola\.example$
```

Use comma-separated values for multiple allowed domains:

```env
AUTH_ALLOWED_EMAIL_DOMAINS=escola.example,staff.escola.example
```

## Email Delivery

Required for invites, notifications, and password flows:

```env
EMAIL_HOST=smtp.example.com
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_HOST_USER=smtp-user
EMAIL_HOST_PASSWORD=smtp-password
DEFAULT_FROM_EMAIL=no-reply@sigee.example
```

Use application-specific SMTP passwords where supported.

## Authentication

Current provider selection:

```env
AUTH_PROVIDER=google
GOOGLE_CLIENT_ID=your-google-client-id
GOOGLE_CLIENT_SECRET=your-google-client-secret
```

Related frontend build variable:

```env
VITE_GOOGLE_CLIENT_ID=your-google-client-id
```

See [Authentication](authentication.md) for provider status and limitations.

## Feature Flags

Common flags:

```env
FEATURE_SUPER_DIRECTOR=true
FEATURE_GOOGLE_WORKSPACE=true
FEATURE_COMPANY_TUTOR_WORKFLOW=true
FEATURE_DAILY_LOG_VALIDATION=true
FEATURE_RETROACTIVE_CORRECTION=true
FEATURE_LOCAL_AUTH=false
FEATURE_MICROSOFT_AUTH=false
FEATURE_LDAP_AUTH=false
```

Disabled provider flags should remain `false` unless the corresponding provider is implemented and validated.

## Security Settings

Production must set:

```env
DJANGO_DEBUG=False
DJANGO_SECRET_KEY=generate-a-long-random-value
DJANGO_JWT_SIGNING_KEY=generate-a-long-random-value
DJANGO_ALLOWED_HOSTS=www.sigee.example
DJANGO_CORS_ALLOWED_ORIGINS=https://www.sigee.example
DJANGO_CSRF_TRUSTED_ORIGINS=https://www.sigee.example
DJANGO_CACHE_URL=redis://redis:6379/1
```

Generate secrets with:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(64))"
python3 -c "import secrets; print(secrets.token_hex(64))"
```

## Example Local `.env`

```env
ENV=development
DJANGO_DEBUG=True
DJANGO_SECRET_KEY=dev-secret-change-me
SIGEE_INSTITUTION_NAME=Escola de Demonstração
SIGEE_SCHOOL_EMAIL_DOMAIN=escola.example
AUTH_PROVIDER=google
AUTH_ALLOWED_EMAIL_DOMAINS=escola.example
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,backend,web
DJANGO_CORS_ALLOWED_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
DJANGO_CSRF_TRUSTED_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
EMAIL_HOST=sandbox.smtp.example
EMAIL_PORT=2525
EMAIL_USE_TLS=True
DEFAULT_FROM_EMAIL=no-reply@localhost
GOOGLE_CLIENT_ID=your-google-client-id
GOOGLE_CLIENT_SECRET=your-google-client-secret
```
