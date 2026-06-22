# Authentication

SIGEE has a provider abstraction for institutional authentication. The generic codebase currently keeps Google as the functional provider and includes disabled stubs for future providers.

## Current Provider Status

- Google: functional for institutional users.
- Microsoft: provider stub only.
- LDAP: provider stub only.
- Local: provider stub only for institutional users; company/password flows are separate.

Company users and company tutors use application-managed credentials and invite/onboarding flows. They are intentionally separate from institutional Google authentication.

## Provider Selection

Use:

```env
AUTH_PROVIDER=google
```

Supported provider names are recognized by configuration, but only Google is implemented end to end today.

## Google Setup

Configure backend:

```env
AUTH_PROVIDER=google
AUTH_ALLOWED_EMAIL_DOMAINS=escola.example
GOOGLE_CLIENT_ID=your-google-client-id
GOOGLE_CLIENT_SECRET=your-google-client-secret
```

Configure frontend build:

```env
VITE_GOOGLE_CLIENT_ID=your-google-client-id
```

In the Google Cloud Console, configure:

- Authorized JavaScript origins for the frontend domain.
- Authorized redirect/client settings required by the selected Google identity flow.
- Workspace/domain restrictions matching the institution policy.

## Institutional Domain Policy

Institutional user email admission is controlled by:

- `AUTH_ALLOWED_EMAIL_DOMAINS`
- `SIGEE_SCHOOL_EMAIL_DOMAIN`
- `SIGEE_STUDENT_EMAIL_REGEX`
- `SIGEE_DIRECTOR_EMAIL_REGEX`
- `SIGEE_TECHNICIAN_EMAIL_REGEX`

If `AUTH_ALLOWED_EMAIL_DOMAINS` is empty, SIGEE falls back to `SIGEE_SCHOOL_EMAIL_DOMAIN`.

## Future Provider Activation

Before enabling Microsoft, LDAP, or Local institutional auth:

- Implement token/password verification for the provider.
- Map provider identity claims to SIGEE identity fields.
- Validate domain policy and role classification.
- Add provisioning tests.
- Add login, relogin, invite, and rejection tests.
- Add operational documentation for secrets and provider-specific setup.
- Keep company credentials separate unless a deliberate product decision changes that boundary.

## Current Limits

- Google is the only production-ready institutional provider.
- Microsoft, LDAP, and Local provider flags must remain disabled until implementation is complete.
- Existing JWT/cookie behavior is independent of provider selection and should not be changed as part of provider enablement.
