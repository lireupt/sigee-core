# Staging Runbook — Email Uniqueness Hardening

## Goal

Validate the duplicate-email cleanup workflow and the final `User.email`
uniqueness rollout in staging before production promotion.

## Preconditions

- staging database is up to date
- application code includes:
  - duplicate audit command
  - assisted duplicate resolution
  - readiness check
  - email normalization on save
  - migration template at `backend/users/migration_templates/0062_user_email_uniqueness_ready_and_constraint.py`
- operator has database access and can run Django management commands

## Step 1 — Pre-checks

Run:

```bash
python manage.py audit_user_duplicates
python manage.py audit_internship_integrity
python manage.py audit_legacy_timesheets
```

Expected:
- duplicate-email audit shows either zero duplicates or a finite list to resolve
- internship integrity audit does not show new fatal anomalies
- legacy timesheet audit is informational only

Stop and require manual review if:
- duplicate-email output shows unexpected high-volume duplicates
- internship integrity shows broken assignment/daily-log relations
- operators cannot clearly identify the owner of a duplicate email

## Step 2 — Classify each duplicate email

For each duplicate email:

```bash
python manage.py resolve_duplicate_users --email <email> --dry-run
```

Expected output includes:
- `classification=...`
- `suggested_survivor_id=...`
- `selected_survivor_id=...`
- reassignment summary
- blockers, if any

Decision points:
- `safe_merge_candidate` or `shell_or_unused_duplicate`
  - proceed to apply if the suggested survivor makes sense
- `manual_review_required`
  - stop automatic resolution and escalate to manual review
- `blocked_conflict`
  - do not apply automatically

## Step 3 — Apply only safe cases

For cases approved by the operator:

```bash
python manage.py resolve_duplicate_users --email <email> --survivor-id <id> --apply
```

Expected:
- merge applies successfully
- losing users are deactivated and tombstoned
- relations are reassigned to the survivor

Stop and require manual review if:
- command refuses apply
- suggested survivor appears wrong
- reassignment list includes unexpected operational ownership

## Step 4 — Re-audit

Run:

```bash
python manage.py audit_user_duplicates
python manage.py check_user_email_uniqueness_ready
```

Expected:
- audit reports zero duplicate normalized emails
- readiness returns success:
  - `summary ready=True duplicate_emails=0`

Stop if:
- any duplicate email remains
- readiness fails

## Step 5 — Promote the migration template

Only after readiness passes:

1. copy:
   - `backend/users/migration_templates/0062_user_email_uniqueness_ready_and_constraint.py`
2. into:
   - `backend/users/migrations/0062_user_email_uniqueness_ready_and_constraint.py`

Then run:

```bash
python manage.py migrate users 0062
```

Expected:
- migration precheck passes
- emails are normalized
- uniqueness constraint is created

Stop immediately if:
- migration precheck fails
- migration raises any duplicate-related error

## Step 6 — Post-migration smoke tests

Run in this order:

1. `python manage.py audit_user_duplicates`
2. Google login test
3. company password login test
4. dev school password login test
5. invite acceptance test
6. company self-signup duplicate rejection test
7. admin/manual user creation duplicate rejection test
8. internship student -> director tracking smoke test

Expected:
- no duplicate emails found
- auth flows still work
- duplicate creation attempts fail cleanly
- internship tracking remains intact

## Go / No-Go

Go if:
- duplicate audit is clean
- readiness passed before migration
- migration succeeded
- smoke tests passed

No-Go if:
- any duplicate remains
- any auth flow regresses
- internship tracking/progress behavior changes unexpectedly
