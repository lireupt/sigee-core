"""Role classification for the informed-consent feature.

The central rule of this feature is *who can be blocked*:

- **Adults** (course directors, super directors, companies, company tutors,
  platform admins / staff) must accept a mandatory digital consent on first
  login. A pending mandatory consent blocks their operational area.
- **Students** are *never* blocked by consent. The guardian authorization for
  a (possibly under-age) student is recorded for documentation purposes only
  and is managed by the school — it never gates login, dashboard, daily logs
  or any operational feature.

Keep this module free of Django model imports so it can be used from
migrations, services and serializers without circular-import risk.
"""

from __future__ import annotations

# Runtime ``User.role`` values treated as adult identities for consent
# blocking. ``platform_admin`` is included; ``is_staff``/``is_superuser`` are
# treated as adults too (see :func:`consents.services.is_adult_user`).
ADULT_ROLES = frozenset(
    {
        "director",
        "super_director",
        "company",
        "company_tutor",
        "platform_admin",
        "staff_technician",
    }
)

# Roles that must never be blocked by consent.
STUDENT_ROLES = frozenset({"student"})

# Suggested document codes (see feature spec). These are not enforced as an
# enum on the model so the school can introduce new codes without a migration,
# but they are the canonical ones the rest of the system expects.
CODE_ADULT_RESEARCH_CONSENT = "adult_research_consent"
CODE_ADULT_PLATFORM_USAGE_CONSENT = "adult_platform_usage_consent"
CODE_STUDENT_GUARDIAN_AUTHORIZATION = "student_guardian_authorization"
CODE_STUDENT_ASSENT = "student_assent"

STUDENT_GUARDIAN_AUTHORIZATION_CODE = CODE_STUDENT_GUARDIAN_AUTHORIZATION
