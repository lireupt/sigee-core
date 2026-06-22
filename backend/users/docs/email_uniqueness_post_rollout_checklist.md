# Post-Rollout Verification Checklist

## Identity and auth

- [ ] `python manage.py audit_user_duplicates` returns zero duplicates
- [ ] Google login works for an existing account
- [ ] company password login works for an approved company account
- [ ] dev school password login works for supported test accounts
- [ ] duplicate-email login ambiguity no longer exists in runtime data

## Invites and signup

- [ ] company invite acceptance works
- [ ] school/student invite acceptance works
- [ ] company self-signup still works for a brand-new email
- [ ] company self-signup rejects an already-existing email cleanly

## Admin / manual creation

- [ ] admin/manual user creation still works for a unique email
- [ ] admin/manual user creation fails cleanly for an existing email

## Internship tracking

- [ ] student can access the canonical daily-log flow
- [ ] student can submit or edit a daily log entry
- [ ] director can review and approve the entry
- [ ] progress updates correctly after approval
- [ ] missing-day detection still behaves correctly

## Final confidence check

- [ ] readiness command still passes
- [ ] no unexpected auth or identity errors in logs after rollout
