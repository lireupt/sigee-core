from io import StringIO

import pytest
from django.core.management import call_command

from users.models import Course, SchoolYear, StudentEnrollment, StudentProfile, User


@pytest.mark.django_db
def test_audit_user_duplicates_reports_duplicate_emails_and_related_profiles():
    course = Course.objects.create(name="Informática", code="INF-AUDIT")
    school_year = SchoolYear.objects.create(
        code="2025/2026-AUDIT",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )

    first = User.objects.create_user(
        username="dup_a",
        email="dup@example.com",
        role="student",
        password="pass",
    )
    second = User.objects.create_user(
        username="dup_b",
        email="dup@example.com",
        role="student",
        password="pass",
        is_active=False,
    )
    profile = StudentProfile.objects.create(user=first, course=course, curso=course.name)
    StudentEnrollment.objects.create(student_profile=profile, school_year=school_year, course=course)

    out = StringIO()
    call_command("audit_user_duplicates", stdout=out)
    output = out.getvalue()

    assert "=== Audit: Duplicate User Emails ===" in output
    assert "email=dup@example.com duplicates=2" in output
    assert f"id={first.id} username=dup_a active=True role=student student_profile=True" in output
    assert f"id={second.id} username=dup_b active=False role=student student_profile=False" in output
    assert "summary duplicate_emails=1 users_involved=2 active_users=1" in output


@pytest.mark.django_db
def test_audit_user_duplicates_reports_clean_state_when_no_duplicates():
    User.objects.create_user(username="solo", email="solo@example.com", role="student", password="pass")

    out = StringIO()
    call_command("audit_user_duplicates", stdout=out)
    output = out.getvalue()

    assert "No duplicate emails found." in output
    assert "summary duplicate_emails=0 users_involved=0 active_users=0" in output
