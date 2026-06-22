# Duplicate Email Resolution — Operator Summary

## Classification meanings

### `safe_merge_candidate`

Meaning:
- one user is clearly the real operational identity
- duplicate rows only have lightweight or safely reassignable relations

What can be done:
- may be auto-applied with `resolve_duplicate_users --apply`

What to inspect before applying:
- suggested survivor id
- whether the survivor owns the real student/company/director identity
- reassignment counts shown in dry-run

### `shell_or_unused_duplicate`

Meaning:
- duplicate row is effectively a shell
- typically inactive, no meaningful profile, no operational ownership

What can be done:
- may be auto-applied with `resolve_duplicate_users --apply`

What to inspect before applying:
- losing row really has no meaningful profile or operational history
- survivor is clearly the real account

### `manual_review_required`

Meaning:
- more than one row still looks like a viable user identity
- for example multiple active accounts or activity signals on more than one row

What can be done:
- do not auto-apply
- operator must decide the survivor manually

What evidence to inspect:
- active status
- last login
- password usability
- notifications/login events
- role and ownership context
- whether both rows were actually used by different people

### `blocked_conflict`

Meaning:
- conflicting core identities exist
- for example more than one `StudentProfile`, `CompanyProfile`, or `DirectorProfile`
- or conflicting operational ownership prevents safe merge

What can be done:
- automatic merge must not be used
- requires manual review and likely manual reassignment plan

What evidence to inspect:
- which profile is the true operational account
- which enrollments/assignments/daily logs belong to whom
- whether any row should be retained only for historical reference

## What can be auto-applied

Auto-apply is only appropriate for:
- `safe_merge_candidate`
- `shell_or_unused_duplicate`

And only when:
- dry-run shows no blockers
- suggested survivor is confirmed by the operator

## What must always be reviewed manually

- `manual_review_required`
- `blocked_conflict`
- any case where the suggested survivor looks wrong
- any case where reassignment touches unexpected operational relations

## Evidence to inspect before choosing a survivor

Check:
- linked profile type:
  - `StudentProfile`
  - `CompanyProfile`
  - `DirectorProfile`
- enrollments
- accepted assignments
- daily logs
- company relations
- school responsibilities / operational memberships
- last login
- whether the account is active
- whether it has usable auth state

Preferred survivor signals:
1. account owning accepted assignments / daily logs
2. account owning the real profile used in operations
3. account with recent valid activity
4. account already used by canonical internship tracking
5. empty/shell rows should lose
