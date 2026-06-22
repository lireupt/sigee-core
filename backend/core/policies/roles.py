"""Legacy role predicates.

These helpers currently answer questions about the singular runtime identity
stored in ``User.role``. They do not yet model additive school
responsibilities or acting context; that migration is intentionally phased.
"""


def is_authenticated(user) -> bool:
    return bool(user and getattr(user, "is_authenticated", False))


def is_system_admin(user) -> bool:
    return bool(is_authenticated(user) and getattr(user, "is_superuser", False))


def is_admin(user) -> bool:
    return bool(is_authenticated(user) and (getattr(user, "is_staff", False) or getattr(user, "is_superuser", False)))


def is_super_director(user) -> bool:
    return bool(is_authenticated(user) and getattr(user, "role", None) == "super_director")


def is_platform_admin(user) -> bool:
    return bool(is_authenticated(user) and getattr(user, "role", None) == "platform_admin")


def is_course_director(user) -> bool:
    return bool(is_authenticated(user) and getattr(user, "role", None) == "director")


def is_student(user) -> bool:
    return bool(is_authenticated(user) and getattr(user, "role", None) == "student")


def is_company(user) -> bool:
    return bool(is_authenticated(user) and getattr(user, "role", None) == "company")


def is_company_tutor(user) -> bool:
    return bool(is_authenticated(user) and getattr(user, "role", None) == "company_tutor")


def is_company_side(user) -> bool:
    """True for the company institutional account *or* a company tutor.

    Used by Phase 1+ call-sites that need to recognize both identities as
    belonging to the same company organization. Existing call-sites that
    must remain strictly institutional should keep using ``is_company``.
    """
    return is_company(user) or is_company_tutor(user)


def is_staff_technician(user) -> bool:
    return bool(is_authenticated(user) and getattr(user, "role", None) == "staff_technician")


def resolve_company_profile_for_user(user):
    """Return the ``CompanyProfile`` this user belongs to, or ``None``.

    Works for either the institutional company account (``role="company"``)
    or a company tutor (``role="company_tutor"``). Returns ``None`` for any
    other role or for anonymous users.

    This is read-only and tolerant of missing related objects; callers are
    expected to handle ``None``.
    """
    if not is_authenticated(user):
        return None
    if is_company(user):
        return getattr(user, "company_profile", None)
    if is_company_tutor(user):
        tutor = getattr(user, "company_tutor", None)
        return getattr(tutor, "company", None) if tutor else None
    return None


def effective_role(user) -> str | None:
    return getattr(user, "role", None)
