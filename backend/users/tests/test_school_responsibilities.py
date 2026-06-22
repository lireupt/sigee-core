from datetime import date

import pytest

from users.models import (
    Course,
    DirectorCourse,
    DirectorProfile,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolResponsibility,
    SchoolYear,
    User,
)
from users.services.school_responsibilities import (
    backfill_school_responsibilities,
    get_user_school_responsibilities,
    has_school_responsibility,
)
from users.utils.course_scopes import get_director_course_ids


@pytest.mark.django_db
def test_backfill_adds_director_responsibility_for_director_role():
    user = User.objects.create_user(
        username="dir_resp",
        email="dir_resp@escola.example",
        password="pass",
        role="director",
    )

    created = backfill_school_responsibilities(User.objects.filter(pk=user.pk))

    assert created == 1
    assert get_user_school_responsibilities(user) == {"director"}
    assert has_school_responsibility(user, "director") is True


@pytest.mark.django_db
def test_backfill_adds_super_director_responsibility_for_super_director_role():
    user = User.objects.create_user(
        username="sup_resp",
        email="sup_resp@escola.example",
        password="pass",
        role="super_director",
    )

    created = backfill_school_responsibilities(User.objects.filter(pk=user.pk))

    assert created == 1
    assert get_user_school_responsibilities(user) == {"super_director"}
    assert has_school_responsibility(user, "super_director") is True


@pytest.mark.django_db
def test_backfill_adds_both_responsibilities_for_super_director_with_director_evidence():
    user = User.objects.create_user(
        username="sup_dual",
        email="sup_dual@escola.example",
        password="pass",
        role="super_director",
    )
    profile = DirectorProfile.objects.create(user=user)
    year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Turismo", code="TUR")
    DirectorCourse.objects.create(director=profile, course=course, school_year=year, is_active=True)

    created = backfill_school_responsibilities(User.objects.filter(pk=user.pk))

    assert created == 2
    assert get_user_school_responsibilities(user) == {"director", "super_director"}


@pytest.mark.django_db
def test_backfill_is_idempotent_and_creates_no_duplicate_responsibilities():
    user = User.objects.create_user(
        username="sup_idem",
        email="sup_idem@escola.example",
        password="pass",
        role="super_director",
    )
    DirectorProfile.objects.create(user=user)

    first_created = backfill_school_responsibilities(User.objects.filter(pk=user.pk))
    second_created = backfill_school_responsibilities(User.objects.filter(pk=user.pk))

    assert first_created == 2
    assert second_created == 0
    assert SchoolResponsibility.objects.filter(user=user).count() == 2
    assert get_user_school_responsibilities(user) == {"director", "super_director"}


@pytest.mark.django_db
def test_runtime_behavior_remains_single_role_after_backfill():
    year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Turismo", code="TUR")
    user = User.objects.create_user(
        username="sup_runtime",
        email="sup_runtime@escola.example",
        password="pass",
        role="super_director",
    )
    profile = DirectorProfile.objects.create(user=user)
    DirectorCourse.objects.create(director=profile, course=course, school_year=year, is_active=True)

    backfill_school_responsibilities(User.objects.filter(pk=user.pk))
    user.refresh_from_db()

    assert get_user_school_responsibilities(user) == {"director", "super_director"}
    assert user.role == "super_director"
    # ``super_director`` has platform-global scope: ``None`` (unrestricted).
    # The legacy DirectorCourse fallback is ignored when ``User.role`` is
    # ``super_director``.
    assert get_director_course_ids(user, school_year=year.code) is None


@pytest.mark.django_db
def test_director_group_membership_is_conservative_director_evidence_for_super_director():
    year = SchoolYear.objects.create(
        code="2026/2027",
        starts_on=date(2026, 9, 1),
        ends_on=date(2027, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="TIS", code="TIS")
    user = User.objects.create_user(
        username="sup_group_evidence",
        email="sup_group_evidence@escola.example",
        password="pass",
        role="super_director",
    )
    group = OperationalGroup.objects.create(name="Grupo misto", is_active=True)
    OperationalGroupMembership.objects.create(
        group=group,
        user=user,
        role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
    )
    OperationalGroupCourse.objects.create(group=group, course=course)

    backfill_school_responsibilities(User.objects.filter(pk=user.pk))

    assert get_user_school_responsibilities(user) == {"director", "super_director"}
