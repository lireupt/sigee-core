# Email Uniqueness Preparation

`User.email` is still non-unique at the database level because real datasets
already contain duplicate emails. The system is being prepared for a later
unique constraint, but that constraint must **not** be applied before cleanup.

## Current duplicate classification

When duplicate emails are detected, classify them into one of these buckets:

1. Safe merge candidate
- exactly one active user should survive
- the losing row has no password/login history of value
- roles are compatible or one row is effectively empty
- relations can be reassigned safely

2. Ambiguous operational duplicate
- more than one active user exists
- multiple rows have meaningful relations
- rows span different roles, or multiple profiles exist
- requires manual review before merge

3. Historical shell user
- user row exists only because of a partial invite/signup/login path
- no meaningful profile, enrollment, assignment, company profile, or audit trail
- can usually be deactivated or merged into the surviving row after review

4. Blocked conflict
- more than one duplicate row owns a core one-to-one profile
- or meaningful rows span conflicting operational identities
- automatic merge must refuse and escalate to manual review

## Preferred survivor rules

Prefer keeping the user that has, in order:

1. accepted internship assignments / daily logs / expected days
2. student or company profile with active operational use
3. valid login/password or external-auth activity
4. active invitations already accepted by that user
5. the most complete name/profile metadata

If those signals conflict, require manual review instead of auto-merging.

The assisted merge tooling implements these rules conservatively:
- `shell_or_unused_duplicate`: all losing rows are empty shells
- `safe_merge_candidate`: one row clearly owns the meaningful operational data and the other rows only have reassignable lightweight relations
- `manual_review_required`: more than one row still looks like a viable login identity
- `blocked_conflict`: duplicate set contains conflicting one-to-one/core profiles

## Relations that must be reviewed during merge

- `StudentProfile.user`
- `DirectorProfile.user`
- `CompanyProfile.user`
- `StudentEnrollment.student_profile`
- `InternshipAssignment.enrollment`
- `InternshipDailyLog.student`
- `InternshipDailyLog.director`
- `InternshipDailyLogEntry.reviewed_by`
- notifications, audit/domain events, login events, password reset tokens

## Guardrails already added

- Google login now refuses ambiguous duplicate-email identities.
- Company password login now refuses ambiguous duplicate-email identities.
- Company invite acceptance/signup now refuses ambiguous duplicate-email identities.
- Company self-signup now rejects creating new accounts with an existing email.

## Recommended migration sequence

1. Run `audit_user_duplicates`.
2. Run `resolve_duplicate_users --email <email> --dry-run` for each duplicate set.
3. Apply only the safe cases with `--survivor-id <id> --apply`.
4. Manually resolve ambiguous or blocked duplicates.
5. Run `check_user_email_uniqueness_ready`.
6. Re-run `audit_user_duplicates` until zero duplicates remain.
7. Add the final database uniqueness constraint on `User.email`.

## Final uniqueness migration

The final migration is intentionally self-protecting:

- it checks normalized duplicate emails (`trim + lower`)
- it aborts if any duplicate normalized email still exists
- it normalizes persisted emails to lowercase before adding the constraint
- it enforces uniqueness case-insensitively for non-empty emails

Operators must still run the readiness check manually before applying the
migration. The migration guard is a last safety net, not the primary rollout
process.

## Post-migration validation checklist

Recommended smoke-test order:

1. `python manage.py audit_user_duplicates`
2. `python manage.py check_user_email_uniqueness_ready`
3. apply the uniqueness migration
4. rerun `audit_user_duplicates`
5. validate Google login
6. validate company password login
7. validate dev school password login
8. validate invite acceptance flows
9. validate company self-signup
10. validate admin/manual user creation
11. validate duplicate-resolution commands now report no duplicates

Functional checks after migration:

- Google login with an existing user still signs in correctly
- company password login still works for approved companies
- dev school password login still works for supported test accounts
- company invite acceptance still creates/links the correct user
- school invite acceptance still creates/links the correct user
- company self-signup still rejects an already-existing email
- platform/admin creation of users fails cleanly on duplicate email

Rollback notes:

- if the migration fails during the precheck, no schema change was applied
- if post-migration auth validation fails, revert the deployment and database
  migration together
- do not reintroduce duplicate users manually after the constraint is active;
  investigate the failing flow instead
