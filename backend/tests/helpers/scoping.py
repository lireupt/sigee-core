from __future__ import annotations

from users.models import (
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolResponsibility,
)

from .director_scope import assign_director_to_course, assign_super_director_to_course


def acting_as(client, context: str):
    client.defaults["HTTP_X_ACTING_CONTEXT"] = context
    return client


def ensure_effective_school_responsibility(user, context: str):
    responsibility, created = SchoolResponsibility.objects.get_or_create(
        user=user,
        responsibility=context,
        defaults={"is_active": True},
    )
    if not created and not responsibility.is_active:
        responsibility.is_active = True
        responsibility.save(update_fields=["is_active", "updated_at"])
    return responsibility


def ensure_super_director_scope(user, course, *, group_name: str | None = None):
    ensure_effective_school_responsibility(
        user, SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR
    )
    return assign_super_director_to_course(user, course, group_name=group_name)


def ensure_director_scope(user, course, **kwargs):
    ensure_effective_school_responsibility(
        user, SchoolResponsibility.RESPONSIBILITY_DIRECTOR
    )
    return assign_director_to_course(user, course, **kwargs)


def ensure_operational_group_membership(
    *,
    group_name: str,
    user,
    role: str,
    courses=(),
) -> OperationalGroup:
    group, _ = OperationalGroup.objects.get_or_create(
        name=group_name,
        defaults={"is_active": True},
    )
    OperationalGroupMembership.objects.get_or_create(
        group=group,
        user=user,
        role_in_group=role,
    )
    for course in courses:
        OperationalGroupCourse.objects.get_or_create(group=group, course=course)
    return group
