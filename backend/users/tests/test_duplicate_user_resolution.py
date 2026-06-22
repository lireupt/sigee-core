from io import StringIO

import pytest
from django.core.management import CommandError, call_command
from django.utils import timezone

from internships.models import InternshipAssignment, InternshipDailyLog
from users.models import (
    CompanyProfile,
    Course,
    Notification,
    SchoolResponsibility,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)
from users.services.duplicate_users import (
    CLASSIFICATION_BLOCKED,
    CLASSIFICATION_MANUAL,
    CLASSIFICATION_SAFE_MERGE,
    CLASSIFICATION_SHELL,
    build_duplicate_merge_plan,
    classify_duplicate_email,
)


@pytest.fixture
def active_year():
    return SchoolYear.objects.create(
        code="2025/2026-DUPE",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )


@pytest.fixture
def course():
    return Course.objects.create(name="Informática", code="INF-DUPE")


@pytest.mark.django_db
def test_duplicate_email_classifies_shell_duplicates(course, active_year):
    survivor = User.objects.create_user(
        username="student_real",
        email="shell@example.com",
        role="student",
        password="pass",
    )
    profile = StudentProfile.objects.create(user=survivor, course=course, curso=course.name)
    StudentEnrollment.objects.create(student_profile=profile, school_year=active_year, course=course)

    shell = User.objects.create_user(
        username="student_shell",
        email="shell@example.com",
        role="student",
        password="pass",
        is_active=False,
    )
    shell.set_unusable_password()
    shell.save(update_fields=["password"])

    result = classify_duplicate_email("shell@example.com")

    assert result.category == CLASSIFICATION_SHELL
    assert result.suggested_survivor_id == survivor.id


@pytest.mark.django_db
def test_duplicate_email_classifies_safe_merge_candidate(course, active_year):
    survivor = User.objects.create_user(
        username="student_merge",
        email="merge@example.com",
        role="student",
        password="pass",
    )
    profile = StudentProfile.objects.create(user=survivor, course=course, curso=course.name)
    StudentEnrollment.objects.create(student_profile=profile, school_year=active_year, course=course)

    duplicate = User.objects.create_user(
        username="student_aux",
        email="merge@example.com",
        role="student",
        password="pass",
        is_active=False,
    )
    Notification.objects.create(
        recipient=duplicate,
        type="test",
        title="Legacy",
        message="Legacy duplicate notification",
    )

    result = classify_duplicate_email("merge@example.com")

    assert result.category == CLASSIFICATION_SAFE_MERGE
    assert result.suggested_survivor_id == survivor.id


@pytest.mark.django_db
def test_duplicate_email_classifies_manual_review_when_two_active_login_identities():
    first = User.objects.create_user(
        username="active_a",
        email="manual@example.com",
        role="student",
        password="pass",
    )
    second = User.objects.create_user(
        username="active_b",
        email="manual@example.com",
        role="student",
        password="pass",
    )
    first.last_login = timezone.now()
    first.save(update_fields=["last_login"])
    second.last_login = timezone.now()
    second.save(update_fields=["last_login"])

    result = classify_duplicate_email("manual@example.com")

    assert result.category == CLASSIFICATION_MANUAL
    assert result.suggested_survivor_id is not None


@pytest.mark.django_db
def test_duplicate_email_classifies_blocked_conflict_when_both_have_profiles(course):
    first = User.objects.create_user(
        username="student_one",
        email="blocked@example.com",
        role="student",
        password="pass",
    )
    second = User.objects.create_user(
        username="student_two",
        email="blocked@example.com",
        role="student",
        password="pass",
    )
    StudentProfile.objects.create(user=first, course=course, curso=course.name)
    StudentProfile.objects.create(user=second, course=course, curso=course.name)

    result = classify_duplicate_email("blocked@example.com")

    assert result.category == CLASSIFICATION_BLOCKED
    assert any("StudentProfile" in blocker for blocker in result.blockers)


@pytest.mark.django_db
def test_resolve_duplicate_users_dry_run_reports_plan(course, active_year):
    survivor = User.objects.create_user(
        username="dry_survivor",
        email="dry@example.com",
        role="student",
        password="pass",
    )
    profile = StudentProfile.objects.create(user=survivor, course=course, curso=course.name)
    StudentEnrollment.objects.create(student_profile=profile, school_year=active_year, course=course)
    duplicate = User.objects.create_user(
        username="dry_duplicate",
        email="dry@example.com",
        role="student",
        password="pass",
        is_active=False,
    )
    duplicate.set_unusable_password()
    duplicate.save(update_fields=["password"])

    out = StringIO()
    call_command("resolve_duplicate_users", "--email", "dry@example.com", stdout=out)
    output = out.getvalue()

    assert "classification=shell_or_unused_duplicate" in output
    assert f"selected_survivor_id={survivor.id}" in output
    assert "summary dry_run=True can_apply=True" in output


@pytest.mark.django_db
def test_resolve_duplicate_users_apply_reassigns_safe_relations(course, active_year):
    survivor = User.objects.create_user(
        username="apply_survivor",
        email="apply@example.com",
        role="student",
        password="pass",
    )
    duplicate = User.objects.create_user(
        username="apply_duplicate",
        email="apply@example.com",
        role="student",
        password="pass",
        is_active=False,
    )
    profile = StudentProfile.objects.create(user=duplicate, course=course, curso=course.name)
    StudentEnrollment.objects.create(student_profile=profile, school_year=active_year, course=course)
    Notification.objects.create(
        recipient=duplicate,
        type="test",
        title="Duplicate",
        message="Needs reassignment",
    )
    SchoolResponsibility.objects.create(user=duplicate, responsibility=SchoolResponsibility.RESPONSIBILITY_DIRECTOR)

    out = StringIO()
    call_command(
        "resolve_duplicate_users",
        "--email",
        "apply@example.com",
        "--survivor-id",
        str(survivor.id),
        "--apply",
        stdout=out,
    )

    survivor.refresh_from_db()
    duplicate.refresh_from_db()

    assert StudentProfile.objects.get(pk=profile.pk).user_id == survivor.id
    assert Notification.objects.get(title="Duplicate").recipient_id == survivor.id
    assert SchoolResponsibility.objects.get(
        responsibility=SchoolResponsibility.RESPONSIBILITY_DIRECTOR
    ).user_id == survivor.id
    assert duplicate.is_active is False
    assert duplicate.email.endswith("@dedupe.invalid")


@pytest.mark.django_db
def test_resolve_duplicate_users_apply_refuses_ambiguous_case():
    first = User.objects.create_user(
        username="ambig_a",
        email="ambig@example.com",
        role="student",
        password="pass",
    )
    second = User.objects.create_user(
        username="ambig_b",
        email="ambig@example.com",
        role="student",
        password="pass",
    )
    first.last_login = timezone.now()
    first.save(update_fields=["last_login"])
    second.last_login = timezone.now()
    second.save(update_fields=["last_login"])

    with pytest.raises(CommandError):
        call_command(
            "resolve_duplicate_users",
            "--email",
            "ambig@example.com",
            "--survivor-id",
            str(first.id),
            "--apply",
        )


@pytest.mark.django_db
def test_check_user_email_uniqueness_ready_fails_when_duplicates_exist():
    User.objects.create_user(username="ready_a", email="ready@example.com", role="student", password="pass")
    User.objects.create_user(username="ready_b", email="ready@example.com", role="student", password="pass")

    out = StringIO()
    with pytest.raises(CommandError):
        call_command("check_user_email_uniqueness_ready", stdout=out)

    assert "duplicate email=ready@example.com count=2" in out.getvalue()


@pytest.mark.django_db
def test_check_user_email_uniqueness_ready_passes_when_no_duplicates():
    User.objects.create_user(username="ready_solo", email="solo-ready@example.com", role="student", password="pass")

    out = StringIO()
    call_command("check_user_email_uniqueness_ready", stdout=out)

    output = out.getvalue()
    assert "No duplicate emails found." in output
    assert "summary ready=True duplicate_emails=0" in output


@pytest.mark.django_db
def test_check_user_email_uniqueness_ready_fails_for_case_insensitive_duplicates():
    User.objects.create_user(username="case_a", email="CaseDup@example.com", role="student", password="pass")
    User.objects.create_user(username="case_b", email="casedup@example.com", role="student", password="pass")

    out = StringIO()
    with pytest.raises(CommandError):
        call_command("check_user_email_uniqueness_ready", stdout=out)

    assert "duplicate email=casedup@example.com count=2" in out.getvalue()


@pytest.mark.django_db
def test_user_save_normalizes_email():
    user = User.objects.create_user(
        username="normalize_me",
        email="  MixedCase@Example.COM  ",
        role="student",
        password="pass",
    )

    user.refresh_from_db()
    assert user.email == "mixedcase@example.com"
