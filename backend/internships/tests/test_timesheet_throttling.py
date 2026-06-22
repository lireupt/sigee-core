from datetime import date

import pytest
from django.core.cache import cache
from django.test import override_settings
from rest_framework import status
from rest_framework.settings import api_settings
from rest_framework.test import APIClient
from rest_framework.throttling import ScopedRateThrottle

from internships.models import Internship, InternshipAssignment, TimesheetEntry
from users.models import CompanyProfile, Course, SchoolYear, StudentEnrollment, StudentProfile, User


@pytest.fixture
def throttle_cache():
    cache.clear()
    yield cache
    cache.clear()


def _build_timesheet_entry():
    year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="THR", code="THR")
    director = User.objects.create_user(
        username="dir_thr_ts",
        email="dir_thr_ts@escola.example",
        role="director",
        password="pass",
    )
    student = User.objects.create_user(
        username="stud_thr_ts",
        email="stud_thr_ts@escola.example",
        role="student",
        password="pass",
    )
    company_user = User.objects.create_user(
        username="comp_thr_ts",
        email="comp_thr_ts@example.com",
        role="company",
        password="pass",
    )
    company = CompanyProfile.objects.create(
        user=company_user,
        nif="123123123",
        legal_name="Throttle Co",
        company_email=company_user.email,
        contact_name="Owner",
        contact_email="owner@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    enrollment = StudentEnrollment.objects.create(student_profile=profile, school_year=year, course=course)
    internship = Internship.objects.create(
        company=company,
        course=course,
        title="Throttle Internship",
        description="D",
        slots=1,
        location="PT",
        status=Internship.STATUS_ACTIVE,
        start_date=date(2025, 10, 1),
        end_date=date(2026, 6, 30),
    )
    InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    entry = TimesheetEntry.objects.create(
        internship=internship,
        student=student,
        academic_year=year.code,
        date=date(2025, 11, 10),
        start_time="09:00",
        end_time="10:00",
        break_minutes=0,
        total_minutes=60,
        notes="initial",
    )
    return student, entry


@pytest.mark.django_db
def test_timesheet_write_throttled_after_limit(settings, throttle_cache):
    student, entry = _build_timesheet_entry()
    client = APIClient()
    client.force_authenticate(student)

    rest_conf = settings.REST_FRAMEWORK.copy()
    rest_conf["DEFAULT_THROTTLE_CLASSES"] = [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ]
    throttle_rates = rest_conf.get("DEFAULT_THROTTLE_RATES", {}).copy()
    throttle_rates["timesheet_write"] = "2/minute"
    rest_conf["DEFAULT_THROTTLE_RATES"] = throttle_rates

    with override_settings(REST_FRAMEWORK=rest_conf, DISABLE_THROTTLING=False):
        api_settings.reload()
        previous_rates = ScopedRateThrottle.THROTTLE_RATES
        ScopedRateThrottle.THROTTLE_RATES = rest_conf["DEFAULT_THROTTLE_RATES"]
        try:
            ok1 = client.patch(f"/api/timesheets/{entry.id}/", {"notes": "v1"}, format="json")
            ok2 = client.patch(f"/api/timesheets/{entry.id}/", {"notes": "v2"}, format="json")
            blocked = client.patch(f"/api/timesheets/{entry.id}/", {"notes": "v3"}, format="json")
        finally:
            ScopedRateThrottle.THROTTLE_RATES = previous_rates
            api_settings.reload()

    assert ok1.status_code == status.HTTP_200_OK
    assert ok2.status_code == status.HTTP_200_OK
    assert blocked.status_code == status.HTTP_429_TOO_MANY_REQUESTS
    assert blocked.data.get("error", {}).get("code") == "throttled"


@pytest.mark.django_db
def test_timesheet_read_endpoint_not_throttled_by_write_scope(settings, throttle_cache):
    student, entry = _build_timesheet_entry()
    client = APIClient()
    client.force_authenticate(student)

    rest_conf = settings.REST_FRAMEWORK.copy()
    rest_conf["DEFAULT_THROTTLE_CLASSES"] = [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ]
    throttle_rates = rest_conf.get("DEFAULT_THROTTLE_RATES", {}).copy()
    throttle_rates["timesheet_write"] = "2/minute"
    rest_conf["DEFAULT_THROTTLE_RATES"] = throttle_rates

    with override_settings(REST_FRAMEWORK=rest_conf, DISABLE_THROTTLING=False):
        api_settings.reload()
        previous_rates = ScopedRateThrottle.THROTTLE_RATES
        ScopedRateThrottle.THROTTLE_RATES = rest_conf["DEFAULT_THROTTLE_RATES"]
        try:
            client.patch(f"/api/timesheets/{entry.id}/", {"notes": "v1"}, format="json")
            client.patch(f"/api/timesheets/{entry.id}/", {"notes": "v2"}, format="json")
            client.patch(f"/api/timesheets/{entry.id}/", {"notes": "v3"}, format="json")
            read_resp = client.get("/api/timesheets/progress/")
        finally:
            ScopedRateThrottle.THROTTLE_RATES = previous_rates
            api_settings.reload()

    assert read_resp.status_code == status.HTTP_200_OK
