# Production Runbook — Email Uniqueness Hardening

## Goal

Promote final `User.email` uniqueness in production only after staging has
already validated the same cleanup and migration sequence.

## Mandatory preconditions

- staging rollout completed successfully
- duplicate cleanup plan has been reviewed by responsible operators
- database backup/restore procedure is confirmed
- release window is approved
- responsible engineer and operator are both available during rollout

## Go / No-Go gates before any production change

Go only if all are true:
- staging migration succeeded
- staging smoke tests passed
- production duplicate inventory has been reviewed
- all `manual_review_required` and `blocked_conflict` cases are resolved
- rollback owner is assigned

No-Go if any are true:
- unresolved duplicate emails remain
- survivor choice is uncertain for any production duplicate set
- no recent verified backup exists
- auth/invite flows are currently unstable

## Step 1 — Backup and release window confirmation

Before touching data:

- confirm a fresh production database backup exists
- confirm rollback steps are documented and assigned
- confirm no concurrent manual user-import or identity-maintenance operation is running

## Step 2 — Pre-rollout audits

Run:

```bash
python manage.py audit_user_duplicates
python manage.py audit_internship_integrity
python manage.py audit_legacy_timesheets
```

Expected:
- duplicate audit matches the reviewed resolution set
- no unexpected integrity regressions

Stop if:
- new duplicates appeared since signoff
- integrity issues suggest broader data instability

## Step 3 — Resolve only approved safe cases

For each duplicate approved for auto-resolution:

```bash
python manage.py resolve_duplicate_users --email <email> --dry-run
python manage.py resolve_duplicate_users --email <email> --survivor-id <id> --apply
```

Operator checks before apply:
- selected survivor matches the reviewed plan
- losing users are shells or clearly secondary
- reassignment list is expected
- no blockers are present

Manual signoff required before any `--apply` on production.

## Step 4 — Manual resolution of non-safe cases

Do not promote migration while any of these remain:
- `manual_review_required`
- `blocked_conflict`

Manual review must confirm:
- which account survives
- which relations move
- whether any historical record must remain untouched

## Step 5 — Final readiness gate

Run:

```bash
python manage.py audit_user_duplicates
python manage.py check_user_email_uniqueness_ready
```

Production go gate:
- duplicate audit returns zero
- readiness returns `ready=True`

If either fails:
- stop rollout
- do not promote the migration template

## Step 6 — Promote and apply the migration

Only after explicit go decision:

1. copy:
   - `backend/users/migration_templates/0062_user_email_uniqueness_ready_and_constraint.py`
2. into:
   - `backend/users/migrations/0062_user_email_uniqueness_ready_and_constraint.py`
3. run:

```bash
python manage.py migrate users 0062
```

Expected:
- migration precheck passes
- email normalization runs
- final uniqueness constraint is added

Stop immediately if:
- migration fails its own readiness precheck
- any schema/data error occurs

## Step 7 — Immediate post-migration validation

Run in this order:

1. `python manage.py audit_user_duplicates`
2. Google login validation
3. company password login validation
4. dev school password login validation
5. invite acceptance validation
6. company self-signup validation
7. admin/manual duplicate-email creation rejection validation
8. canonical internship tracking smoke test

Expected:
- no duplicate emails exist
- auth and invite flows behave normally
- duplicate creation is rejected cleanly
- internship tracking is unaffected

## Rollback reminders

- if migration precheck fails, no schema change was applied
- if post-migration validation fails:
  - pause rollout
  - revert deployment and database migration together
- do not manually recreate duplicate users after uniqueness is active
- investigate and fix the failing flow before retrying rollout
