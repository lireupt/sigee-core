from io import StringIO

import pytest
from django.core.management import call_command
from django.test import override_settings

from users.models import (
    CompanyCourseScope,
    CompanyProfile,
    Course,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    User,
)
from users.services.notification_recipients import audit_company_notification_scope_cases


def _company(slug, **kwargs):
    user = User.objects.create_user(
        username=f"audit_company_{slug}",
        email=f"audit_company_{slug}@example.com",
        role="company",
        password="pass",
    )
    defaults = {
        "user": user,
        "nif": kwargs.pop("nif", "8" + str(User.objects.count()).zfill(8)),
        "legal_name": f"Audit Company {slug}",
        "company_email": f"audit_company_{slug}@example.com",
        "contact_name": "Ana",
        "contact_email": f"ana_{slug}@example.com",
        "status": CompanyProfile.STATUS_PENDING,
    }
    defaults.update(kwargs)
    return CompanyProfile.objects.create(**defaults)


def _school_year(status=SchoolYear.STATUS_ACTIVE):
    return SchoolYear.objects.create(
        code=f"2025/2026-{User.objects.count()}",
        starts_on="2025-09-01",
        ends_on="2026-07-31",
        status=status,
    )


def _link_super_director_to_course(super_director, school_year, course):
    group = OperationalGroup.objects.create(
        name=f"Audit group {super_director.username}",
        is_active=True,
    )
    OperationalGroupMembership.objects.create(
        group=group,
        user=super_director,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    OperationalGroupCourse.objects.create(group=group, course=course)


@pytest.mark.django_db
def test_audit_reports_company_without_scope_or_requested_courses():
    _school_year()
    company = _company("no_scope")

    rows = audit_company_notification_scope_cases()

    assert len(rows) == 1
    assert rows[0]["company_id"] == company.id
    assert rows[0]["fallback_would_be_used"] is True
    assert rows[0]["reasons"] == ["no_explicit_company_course_scope", "no_requested_course_ids"]
    assert "Record requested course preferences" in rows[0]["recommended_action"]


@pytest.mark.django_db
@override_settings(REQUIRE_ACTIVE_SCHOOL_YEAR=True)
def test_audit_reports_requested_courses_without_active_school_year():
    course = Course.objects.create(name="Informática", code="INF")
    company = _company("no_year", requested_course_ids=[course.id])

    rows = audit_company_notification_scope_cases()

    assert len(rows) == 1
    assert rows[0]["company_id"] == company.id
    assert rows[0]["fallback_would_be_used"] is True
    assert rows[0]["reasons"] == ["no_explicit_company_course_scope", "no_active_school_year"]
    assert "Activate a school year" in rows[0]["recommended_action"]


@pytest.mark.django_db
def test_audit_reports_missing_scoped_super_director_for_requested_course():
    school_year = _school_year()
    course = Course.objects.create(name="Gestão", code="GES")
    company = _company("no_super", requested_course_ids=[course.id])

    rows = audit_company_notification_scope_cases()

    assert len(rows) == 1
    assert rows[0]["company_id"] == company.id
    assert rows[0]["fallback_would_be_used"] is False
    assert rows[0]["reasons"] == ["no_explicit_company_course_scope", "no_scoped_super_director"]
    assert "requested course/year" in rows[0]["recommended_action"]


@pytest.mark.django_db
def test_audit_reports_missing_scoped_super_director_for_explicit_scope():
    school_year = _school_year()
    course = Course.objects.create(name="Design", code="DSG")
    company = _company("explicit_no_super")
    CompanyCourseScope.objects.create(company=company, course=course, school_year=school_year, is_active=True)

    rows = audit_company_notification_scope_cases()

    assert len(rows) == 1
    assert rows[0]["company_id"] == company.id
    assert rows[0]["fallback_would_be_used"] is False
    assert rows[0]["reasons"] == ["no_scoped_super_director"]
    assert "company's scoped course/year" in rows[0]["recommended_action"]


@pytest.mark.django_db
def test_audit_ignores_scoped_company_with_responsible_super_director():
    school_year = _school_year()
    course = Course.objects.create(name="Comércio", code="COM")
    company = _company("scoped")
    CompanyCourseScope.objects.create(company=company, course=course, school_year=school_year, is_active=True)
    super_director = User.objects.create_user(
        username="audit_super",
        email="audit_super@escola.example",
        role="super_director",
        password="pass",
    )
    _link_super_director_to_course(super_director, school_year, course)

    assert audit_company_notification_scope_cases() == []


@pytest.mark.django_db
def test_audit_company_notification_scope_command_outputs_summary():
    _school_year()
    company = _company("command")

    out = StringIO()
    call_command("audit_company_notification_scope", stdout=out)

    output = out.getvalue()
    assert "=== Audit: Company Notification Scope ===" in output
    assert f"id={company.id}" in output
    assert f"uuid={company.uuid}" in output
    assert "reasons=no_explicit_company_course_scope,no_requested_course_ids" in output
    assert "summary scope_gaps=1 broad_fallback_cases=1" in output
