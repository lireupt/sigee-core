# SIGEE Frontend

Vue 3 + Vite frontend for the SIGEE internship management platform.

## Setup

```bash
pnpm install
```

## Development Server

Start the development server on `http://localhost:5173`:

```bash
pnpm dev
```

The frontend expects the backend API URL in `VITE_API_BASE_URL`. Use `frontend/.env.example` as the local template and keep real `.env` files out of Git.

## Validation

```bash
pnpm run typecheck
pnpm run test:integrity
pnpm run build
```

The project requires Node `>=22.12` as declared in `package.json`.

## Role Areas

- `/student/*`: student daily-log and assignment surfaces.
- `/director/*`: director operational scope.
- `/super-director/*`: super-director global/school-year scope.
- `/company/*`: company onboarding, offers, assignments, and profile.
- `/administrator/*`: platform administration.

Director company navigation separates operational management from discovery:

- `/director/companies`: "Minhas empresas", for scoped/associated companies.
- `/director/company-catalog`: "Catálogo de empresas", for read-only discovery of approved companies already registered in the grouping and for requesting association to the Director's own course.

Catalog detail actions open an in-page consultation modal instead of navigating to the company management detail view. Association requests from this surface remain pending until Super Director approval.

## Company Area

Company onboarding is a temporary setup step. Until the required company profile data is submitted, company users are routed to `/company/onboarding`; after submission they return to `/company/dashboard` to wait for school validation and annual activation. Once approved, active in the school year, and authorized for at least one course, the company operates from the normal company area and long-term data edits happen in `/company/profile`.

Operational company follow-up now also includes `/company/assignments`, where the company can consult active internships already assigned to it in a read-oriented way. This surface reuses the canonical internship assignment and daily-log data and does not replace DC review authority.

## Production Build

```bash
pnpm build
pnpm preview
```
