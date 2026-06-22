from .roles import (
    is_admin,
    is_course_director,
    is_platform_admin,
    is_super_director,
    is_system_admin,
)


def can_access_super_endpoints(user) -> bool:
    return bool(is_system_admin(user) or is_admin(user) or is_super_director(user))


def can_view_all_courses(user) -> bool:
    # ``super_director`` is a platform-global responsibility: a SuperDC sees
    # every course regardless of ``OperationalGroupMembership`` rows. Those
    # memberships only narrow the ``director`` acting context.
    return bool(is_system_admin(user) or is_admin(user) or is_super_director(user))


def can_invite_students(user) -> bool:
    return bool(is_system_admin(user) or is_admin(user) or is_course_director(user) or is_super_director(user))


def can_invite_companies(user) -> bool:
    return bool(is_system_admin(user) or is_admin(user) or is_course_director(user) or is_super_director(user))


def can_invite_directors(user) -> bool:
    return bool(is_system_admin(user) or is_admin(user) or is_super_director(user))


def can_manage_director_scopes(user) -> bool:
    return bool(is_system_admin(user) or is_admin(user) or is_super_director(user))


def can_override_timesheets(user) -> bool:
    return bool(is_system_admin(user) or is_admin(user) or is_super_director(user))


def can_manage_platform_admins(user) -> bool:
    return bool(is_platform_admin(user))
