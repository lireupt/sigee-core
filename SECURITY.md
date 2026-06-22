# SIGEE Security Notes

This document gathers operational security guidance for SIGEE. For broader
production posture (HSTS, secure cookies, secret generation, etc.) see also
[README.md → Security Notes](README.md#security-notes).

## Content Security Policy (CSP)

CSP is enforced at the **Nginx edge in production**, not in Django. Nginx is
the only public ingress, and the Vue SPA is served directly as static files
from Nginx — Django never participates in serving the SPA, so a Django
middleware (e.g. `django-csp`) would miss the most critical surface and risk
duplicating headers for `/api/`, `/admin/` and `/accounts/`. Keeping CSP in
one place (Nginx) avoids that conflict.

### Where it lives

- Template: [deploy/nginx/default.conf.template](deploy/nginx/default.conf.template)
- Mode switch (Report-Only vs enforce): `CSP_HEADER_NAME` env var, rendered
  via `envsubst` at container startup. Filter allow-list lives in
  [deploy/compose.prod.yml](deploy/compose.prod.yml) (`NGINX_ENVSUBST_FILTER`).
- Default mode: **`Content-Security-Policy-Report-Only`** (never blocks).
- Example: [deploy/.env.prod.example](deploy/.env.prod.example).
- Dev (`docker compose up`, `pnpm run dev`): no CSP is applied. Vite HMR
  relies on `eval` and inline scripts, which any sane CSP forbids — adding
  CSP in dev would break the developer loop without protecting anything.

### Policy summary

Three policies are emitted, one per location class:

1. **SPA (default at server level).** Strict baseline:
   - `default-src 'self'`
   - `script-src 'self' https://accounts.google.com` (no `'unsafe-inline'`,
     no `'unsafe-eval'`; Vite emits ES module bundles)
   - `style-src 'self' 'unsafe-inline'` (Vue/Nuxt UI injects scoped styles
     at runtime; replacing this with hashes/nonces is tracked separately)
   - `img-src 'self' data: blob: https:` (Google avatars, configurable
     institution/company logos)
   - `font-src 'self' data:`
   - `connect-src 'self' https://accounts.google.com https://www.googleapis.com`
   - `frame-src https://accounts.google.com` (GSI sign-in iframe)
   - `frame-ancestors 'none'`, `form-action 'self'`, `base-uri 'self'`,
     `object-src 'none'`, `worker-src 'self' blob:`, `manifest-src 'self'`

2. **`/api/docs/` and `/api/redoc/`.** Swagger UI and Redoc (drf-spectacular)
   pull JS/CSS from `cdn.jsdelivr.net` and fonts from `fonts.gstatic.com`.
   `unsafe-inline` for scripts is required by Swagger UI's runtime
   bootstrap; it is scoped to these two routes only.

3. **`/admin/`.** Django admin uses inline styles and same-origin assets.
   No third-party origins are allowed.

Companion headers set alongside CSP at each location: `X-Content-Type-Options`,
`X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`,
`Permissions-Policy` (camera/mic/geolocation/payment all denied).

> Nginx note: `add_header` inside a `location` block **replaces** every
> `add_header` from the enclosing scope (it does not merge). Each location
> that overrides CSP also re-declares the other security headers — keep
> them in sync if you add a new header at server level.

### How to test

1. **Local template test** (runs in CI via pytest):

   ```bash
   docker compose exec web pytest core/tests/test_csp_template.py
   ```

   Asserts that the template pins the required directives, never allows
   `'unsafe-eval'` or wildcard sources, and that the prod default is
   Report-Only.

2. **In a deployed environment** (Report-Only or enforce):

   ```bash
   curl -sI https://<your-domain>/                  \
     | grep -i 'content-security-policy'
   curl -sI https://<your-domain>/api/docs/         \
     | grep -i 'content-security-policy'
   curl -sI https://<your-domain>/admin/login/      \
     | grep -i 'content-security-policy'
   ```

   You should see `Content-Security-Policy-Report-Only` (or
   `Content-Security-Policy` once enforced) with different policies for
   `/`, `/api/docs/`, and `/admin/`.

3. **Browser**: open DevTools → Console while logging in and navigating
   the app. In Report-Only mode, violations log as warnings; in enforce
   mode they also block the resource.

### How to adjust if you see a blocked resource

1. Reproduce the violation in DevTools (Console + Network tabs) and copy
   the **blocked URI** and **violated directive** from the report.
2. Decide whether the resource should be allowed:
   - If it's a new vendor (analytics, CDN, fonts): add the **exact origin**
     (scheme + host) to the relevant directive in
     [deploy/nginx/default.conf.template](deploy/nginx/default.conf.template).
     Never add `*` or `https:` as a blanket allow.
   - If it's inline JS injected by code we own: refactor to an external file.
     Do **not** add `'unsafe-inline'` to `script-src`.
   - If it's inline CSS we own: prefer external CSS or scoped Vue `<style>`
     (Vite extracts them at build time).
3. Update the matching test in `backend/core/tests/test_csp_template.py`
   so the new directive is pinned.
4. Re-deploy in Report-Only first; verify the violation is gone; then
   promote to enforce by changing `CSP_HEADER_NAME` in `deploy/.env.prod`.

### Rollout: Report-Only → enforce

1. Ship the policy in `CSP_HEADER_NAME=Content-Security-Policy-Report-Only`
   (this is the default in [deploy/.env.prod.example](deploy/.env.prod.example)).
2. Exercise the main flows (login w/ Google, student daily log submission,
   director assignment review, super-director imports, company onboarding,
   Django admin, `/api/docs/`).
3. Collect violations from the browser console (and from any external
   `report-uri` endpoint if you wire one up later).
4. When clean for a full week of typical use, flip:

   ```ini
   # deploy/.env.prod
   CSP_HEADER_NAME=Content-Security-Policy
   ```

   ```bash
   docker compose -f deploy/compose.prod.yml up -d nginx
   ```

5. Re-test the curl checks above; confirm the new header name is present.

## Brute-force protection (throttling + account lockout)

SIGEE defends password login with two independent layers that complement each
other:

| Layer | Scope | Implemented by | Limits |
|---|---|---|---|
| DRF rate throttle | Per IP (+ email) | `users/throttles.py`, `REST_FRAMEWORK.DEFAULT_THROTTLE_RATES` | e.g. `company_login: 5/minute`, `company_password_reset: 5/hour` |
| Account lockout | Per submitted email | [backend/core/security/account_lockout.py](backend/core/security/account_lockout.py) | 5 failed attempts in 15 min → 15 min lockout |

**Why two layers.** A single-IP attacker is stopped by the throttle. A
distributed attacker rotating IPs slips past the throttle (each IP only
sends a few requests), so account lockout is the second gate that counts
failures *by submitted email* and locks the account regardless of source IP.

### How it works (account lockout)

1. Every password failure on `/api/auth/company/login/`,
   `/api/auth/business/login/`, and `/api/auth/school/login/` calls
   `register_failed_attempt(email)`.
2. The cache stores the count under a SHA-256 hash of the lowercased email,
   so the cache backend never holds the email in plaintext.
3. Once `ACCOUNT_LOCKOUT_MAX_ATTEMPTS` (default 5) fail within
   `ACCOUNT_LOCKOUT_WINDOW_SECONDS` (default 15 min), the email is locked
   for `ACCOUNT_LOCKOUT_DURATION_SECONDS` (default 15 min).
4. While locked, every request to the password endpoints returns
   `401 {"detail": "Credenciais inválidas."}` — **byte-identical** to the
   "wrong password" and "unknown email" responses. The locked state never
   leaks to the client.
5. A successful login clears the counter; an active lockout is **not**
   bypassed by a correct password (only the lockout expiry or an admin
   reset can clear it).

### What is not locked (by design)

- **Google OAuth (`/dj-rest-auth/google/`)** — Google is the identity
  provider; we already trust their ID token verification.
- **Refresh, logout, invite acceptance, password reset** — token-based, no
  password to brute-force.
- **Password reset request** — locking on reset requests would let an
  attacker DoS a victim by spamming `forgot password` for their email.
  The DRF throttle (`company_password_reset: 5/hour`) handles abuse here.

### Enumeration resistance

Failures for unknown emails count towards the same lockout bucket as failures
for known emails. Without this, an attacker could distinguish
"email exists / counter ticking" from "email does not exist / counter
silent". With it, the two responses are indistinguishable by timing or by
state transitions visible to the client.

### Admin unlock

```bash
docker compose exec web python manage.py unlock_account victim@example.com
```

The command clears both the failure counter and the lockout flag, and
audit-logs the reset under `account_lockout.admin_reset`. Optionally pass
`--by-user-id 42` to tag the admin actor in the log.

### Tuning

All four knobs live in `core/settings.py` and accept env overrides:

| Env var | Default | Effect |
|---|---|---|
| `ACCOUNT_LOCKOUT_MAX_ATTEMPTS` | 5 | Threshold to trigger lockout |
| `ACCOUNT_LOCKOUT_WINDOW_SECONDS` | 900 | Rolling failure window |
| `ACCOUNT_LOCKOUT_DURATION_SECONDS` | 900 | How long the lockout sticks |
| `DISABLE_ACCOUNT_LOCKOUT` | `False` in prod, `True` in tests | Kill switch |

Tests opt-in to lockout behaviour via
`@override_settings(DISABLE_ACCOUNT_LOCKOUT=False, ...)` — same pattern as
the existing throttling tests.

### Logging

| Event | Level | Where |
|---|---|---|
| `account_lockout.failed_attempt` | INFO | Each failed attempt below threshold |
| `account_lockout.triggered` | WARNING | Lockout activated |
| `account_lockout.admin_reset` | WARNING | Admin cleared a lockout |
| `company_login_locked_out` / `dev_school_login_locked_out` | WARNING | Locked email tried to log in |

Emails are never logged in plaintext from the lockout layer — only a
truncated SHA-256 hash (`email_hash`). The legacy login event log keeps the
masked email (`u***@example.com`) for ops traceability.

## Upload validation

All binary uploads (logos, daily-log evidences, assignment documents, document
templates, final packages, etc.) are validated by a single module:
[backend/core/security/uploads.py](backend/core/security/uploads.py).

### What the validator checks (in order)

1. **Existence** — `None` / empty payload rejected.
2. **Size** — capped per category (10 MB for documents, 5 MB for logos).
3. **Extension allow-list** — per category. Suffixes in `NEVER_ALLOWED_SUFFIXES`
   (`.exe`, `.sh`, `.php`, `.js`, …) are flatly rejected even when accidentally
   added elsewhere.
4. **Declared MIME allow-list** — what the client sent in `Content-Type`,
   compared against the kind's `declared_mimes`.
5. **Magic-byte signature** — first bytes of the payload must match the
   suffix (`%PDF-` for PDF, `\xff\xd8\xff` for JPEG, …).
6. **libmagic real MIME** — `python-magic` reads the first 4 KB and asks
   libmagic what the content really is. If libmagic disagrees with the
   suffix the upload is rejected. libmagic is a soft dependency: if the
   shared library is missing the validator still runs steps 1–5 and logs
   the degradation under `upload_security.libmagic_unavailable`.

Together these gates reject a Windows PE renamed `report.pdf` with
`Content-Type: application/pdf` (the magic-byte check fails at step 5)
*and* a polyglot file whose prefix lies about its real format (step 6).

### Categories

Defined in `core.security.uploads`:

| Spec | Suffixes | Real MIMEs | Cap |
|---|---|---|---|
| `DOCUMENT_KIND` | `.pdf .png .jpg .jpeg .webp` | pdf, jpeg, png, webp | 10 MB |
| `OFFICE_DOCUMENT_KIND` | as above + `.doc .docx` | adds msword, docx, zip, ole | 10 MB |
| `IMAGE_KIND` | `.jpg .jpeg .png .webp` | jpeg, png, webp | 10 MB |
| `LOGO_KIND` | as image + `.svg` | adds svg+xml, xml | 5 MB |

### Where it is wired in

Call sites all go through `core.security.uploads`:

- [internships/serializers.py](backend/internships/serializers.py)
  re-exports `validate_document_upload` and `FileAttachmentValidationMixin`
  for `DocumentTemplateSerializer`, `AssignmentDocumentCreateSerializer`,
  `DailyLogEvidenceUploadSerializer`, `StudentExpectedDayExceptionAttachmentUploadSerializer`.
- `CompanyProfileSerializer.validate_logo` calls `validate_logo_upload`.
- For future endpoints accepting an array of files, call
  `validate_multiple_uploads(files, KIND)` — it rejects the *whole batch*
  if any single file is invalid (no half-stored uploads).

The Django admin is restricted to `platform_admin` users; admin uploads go
through `FileExtensionValidator` on the model fields. The centralised
validator is the security boundary for the public API surface.

### libmagic dependency

`libmagic1` is installed at the Debian layer in
[backend/Dockerfile](backend/Dockerfile) and `python-magic` is pinned in
[backend/requirements.txt](backend/requirements.txt). To temporarily disable
libmagic (for an environment that lacks it), set
`SIGEE_DISABLE_LIBMAGIC=true`; the magic-byte gate still runs.

### Testing

```bash
docker compose exec web pytest core/tests/test_upload_security.py
```

26 tests covering: valid PDF/JPEG/PNG/WebP, fake-PDF with executable bytes,
random-bytes-as-JPEG, empty file, MIME/extension mismatch, oversize, unknown
extension, declared-MIME-not-in-allowlist, libmagic real-MIME cross-check,
batched upload with one invalid file rejecting the entire batch, and the
kind-spec sanity guards that prevent the allow-list from drifting.

### What is intentionally **not** in CSP

- No `report-uri` / `report-to` endpoint is wired up yet. The browser
  console is the only reporting surface during the initial rollout. If
  noise becomes operationally relevant, add an internal endpoint or
  forward to Sentry and update this document.
- `django-csp` is not installed. Reintroduce it only if Django ever serves
  pages that bypass Nginx (e.g. a separate admin host); otherwise the
  Nginx layer is the single source of truth and avoids header duplication.
