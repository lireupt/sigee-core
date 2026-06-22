from __future__ import annotations

from django.db.models import Exists, OuterRef

from users.models import DirectorCourse, DirectorProfile, OperationalGroupMembership, SchoolResponsibility, User


def get_user_school_responsibilities(user) -> set[str]:
    if not user or not getattr(user, "is_authenticated", False):
        return set()
    return set(
        SchoolResponsibility.objects.filter(user=user, is_active=True).values_list("responsibility", flat=True)
    )


def has_school_responsibility(user, code: str) -> bool:
    if not user or not getattr(user, "is_authenticated", False):
        return False
    return SchoolResponsibility.objects.filter(user=user, responsibility=code, is_active=True).exists()


def get_effective_school_responsibilities(user) -> set[str]:
    """Runtime-effective school responsibilities.

    Combines explicit ``SchoolResponsibility`` rows with inferences derived
    from concrete operational scope (``OperationalGroupMembership`` and the
    legacy ``DirectorProfile`` / ``DirectorCourse`` fallbacks). Inference is
    only applied when the user has no explicit ``SchoolResponsibility`` row
    for the same code (active or inactive), so an admin can deactivate a
    responsibility and have that decision honored at runtime.
    """

    if not user or not getattr(user, "is_authenticated", False):
        return set()

    explicit = {
        row["responsibility"]: row["is_active"]
        for row in SchoolResponsibility.objects.filter(user=user).values("responsibility", "is_active")
    }
    effective = {code for code, is_active in explicit.items() if is_active}

    if SchoolResponsibility.RESPONSIBILITY_DIRECTOR not in explicit:
        if user_has_director_responsibility_evidence(user):
            effective.add(SchoolResponsibility.RESPONSIBILITY_DIRECTOR)

    if SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR not in explicit:
        if OperationalGroupMembership.objects.filter(
            user=user,
            role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
        ).exists():
            effective.add(SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR)

    return effective


def has_effective_school_responsibility(user, code: str) -> bool:
    return code in get_effective_school_responsibilities(user)


def user_has_director_responsibility_evidence(user) -> bool:
    """Conservative evidence that a school user also holds director responsibility."""

    if not user:
        return False
    if DirectorProfile.objects.filter(user=user).exists():
        return True
    if OperationalGroupMembership.objects.filter(
        user=user,
        role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
    ).exists():
        return True
    return DirectorCourse.objects.filter(
        director__user=user,
        is_active=True,
    ).exists()


def backfill_school_responsibilities(queryset=None) -> int:
    """Idempotent preparatory backfill for explicit school responsibilities."""

    qs = queryset if queryset is not None else User.objects.all()
    created_or_updated = 0

    director_users = qs.filter(role="director")
    for user in director_users.iterator():
        _, created = SchoolResponsibility.objects.update_or_create(
            user=user,
            responsibility=SchoolResponsibility.RESPONSIBILITY_DIRECTOR,
            defaults={"is_active": True},
        )
        created_or_updated += 1 if created else 0

    super_director_users = qs.filter(role="super_director").annotate(
        has_director_profile=Exists(DirectorProfile.objects.filter(user=OuterRef("pk"))),
        has_active_director_course=Exists(
            DirectorCourse.objects.filter(director__user=OuterRef("pk"), is_active=True)
        ),
        has_director_group_membership=Exists(
            OperationalGroupMembership.objects.filter(
                user=OuterRef("pk"),
                role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
            )
        ),
    )

    for user in super_director_users.iterator():
        _, created_super = SchoolResponsibility.objects.update_or_create(
            user=user,
            responsibility=SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR,
            defaults={"is_active": True},
        )
        created_or_updated += 1 if created_super else 0

        if user.has_director_profile or user.has_active_director_course or user.has_director_group_membership:
            _, created_director = SchoolResponsibility.objects.update_or_create(
                user=user,
                responsibility=SchoolResponsibility.RESPONSIBILITY_DIRECTOR,
                defaults={"is_active": True},
            )
            created_or_updated += 1 if created_director else 0

    return created_or_updated
