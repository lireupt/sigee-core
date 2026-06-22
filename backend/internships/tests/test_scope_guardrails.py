import pytest
from datetime import timedelta
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from tests.helpers.director_scope import assign_director_to_course, ensure_class_group
from users.models import (
    User,
    CompanyProfile,
    Course,
    StudentEnrollment,
    StudentProfile,
    CompanyCourse,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
)
from internships.models import InternshipOffer, InternshipAssignment, Internship, TimesheetEntry
from users.models import SchoolYear


def _link_director_to_course(director, school_year, course, *, curricular_year=2):
    return assign_director_to_course(
        director,
        course,
        school_year=school_year,
        curricular_year=curricular_year,
        class_group_code=f"{curricular_year}A-{course.code}",
        group_name=f"Grupo diretor {director.username} {school_year.code}",
    )


def _enroll(student_profile, school_year, course, *, curricular_year=2):
    code = f"{curricular_year}A-{course.code}"
    cg = ensure_class_group(course, school_year=school_year, curricular_year=curricular_year, code=code)
    return StudentEnrollment.objects.create(
        student_profile=student_profile,
        school_year=school_year,
        course=course,
        class_group=code,
        class_group_ref=cg,
        curricular_year=curricular_year,
    )


@pytest.mark.django_db
def test_director_placements_scoped_by_course():
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    director = User.objects.create_user(username="dir", email="dir@escola.example", role="director", password="pass")
    course_a = Course.objects.create(name="A", code="A")
    course_b = Course.objects.create(name="B", code="B")
    _link_director_to_course(director, school_year, course_a)

    company = User.objects.create_user(username="comp", email="comp@company.com", role="company", password="pass")
    profile = CompanyProfile.objects.create(
        user=company,
        nif="123456789",
        legal_name="ACME",
        company_email="comp@company.com",
        contact_name="Contact",
        contact_email="contact@company.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    CompanyCourse.objects.create(company=profile, course=course_a, is_active=True)
    CompanyCourse.objects.create(company=profile, course=course_b, is_active=True)

    offer_a = InternshipOffer.objects.create(
        company=profile,
        course=course_a,
        title="Offer A",
        description="Desc",
        location="Porto",
        vacancies=1,
        status=InternshipOffer.STATUS_PUBLISHED,
    )
    offer_b = InternshipOffer.objects.create(
        company=profile,
        course=course_b,
        title="Offer B",
        description="Desc",
        location="Porto",
        vacancies=1,
        status=InternshipOffer.STATUS_PUBLISHED,
    )

    student_a = User.objects.create_user(username="a1", email="a1@escola.example", role="student", password="pass")
    student_b = User.objects.create_user(username="a2", email="a2@escola.example", role="student", password="pass")
    profile_a = StudentProfile.objects.create(user=student_a, course=course_a, curso=course_a.name, class_group="12A")
    profile_b = StudentProfile.objects.create(user=student_b, course=course_b, curso=course_b.name, class_group="12B")

    internship_a = Internship.objects.create(
        company=profile,
        course=course_a,
        title="Stage A",
        description="Desc",
        slots=1,
        location="Porto",
        status=Internship.STATUS_APPROVED,
        start_date=timezone.now().date(),
        end_date=timezone.now().date() + timedelta(days=30),
    )
    internship_b = Internship.objects.create(
        company=profile,
        course=course_b,
        title="Stage B",
        description="Desc",
        slots=1,
        location="Porto",
        status=Internship.STATUS_APPROVED,
        start_date=timezone.now().date(),
        end_date=timezone.now().date() + timedelta(days=30),
    )

    InternshipAssignment.objects.create(
        enrollment=_enroll(profile_a, school_year, course_a),
        internship=internship_a,
        proposed_by=director,
    )
    InternshipAssignment.objects.create(
        enrollment=_enroll(profile_b, school_year, course_b),
        internship=internship_b,
        proposed_by=director,
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.get("/api/assignments/")
    assert resp.status_code == status.HTTP_200_OK
    ids = [item["id"] for item in resp.data.get("results", [])]
    assert len(ids) == 1


@pytest.mark.django_db
def test_director_timesheets_scoped_by_course():
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    director = User.objects.create_user(username="dir2", email="dir2@escola.example", role="director", password="pass")
    course_a = Course.objects.create(name="A", code="A")
    course_b = Course.objects.create(name="B", code="B")
    _link_director_to_course(director, school_year, course_a)

    company = User.objects.create_user(username="comp2", email="comp2@company.com", role="company", password="pass")
    profile = CompanyProfile.objects.create(
        user=company,
        nif="987654321",
        legal_name="ACME",
        company_email="comp2@company.com",
        contact_name="Contact",
        contact_email="contact@company.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    CompanyCourse.objects.create(company=profile, course=course_a, is_active=True)
    CompanyCourse.objects.create(company=profile, course=course_b, is_active=True)

    student_a = User.objects.create_user(username="sa", email="sa@escola.example", role="student", password="pass")
    student_b = User.objects.create_user(username="sb", email="sb@escola.example", role="student", password="pass")
    profile_a = StudentProfile.objects.create(user=student_a, course=course_a, curso=course_a.name, class_group="12A")
    profile_b = StudentProfile.objects.create(user=student_b, course=course_b, curso=course_b.name, class_group="12B")

    internship_a = Internship.objects.create(
        company=profile,
        course=course_a,
        title="Stage A",
        description="Desc",
        slots=1,
        location="Porto",
        status=Internship.STATUS_ACTIVE,
        start_date=timezone.now().date() - timedelta(days=10),
        end_date=timezone.now().date() + timedelta(days=10),
    )
    internship_b = Internship.objects.create(
        company=profile,
        course=course_b,
        title="Stage B",
        description="Desc",
        slots=1,
        location="Porto",
        status=Internship.STATUS_ACTIVE,
        start_date=timezone.now().date() - timedelta(days=10),
        end_date=timezone.now().date() + timedelta(days=10),
    )
    InternshipAssignment.objects.create(
        enrollment=_enroll(profile_a, school_year, course_a),
        internship=internship_a,
        proposed_by=director,
    )
    InternshipAssignment.objects.create(
        enrollment=_enroll(profile_b, school_year, course_b),
        internship=internship_b,
        proposed_by=director,
    )

    TimesheetEntry.objects.create(
        internship=internship_a,
        student=student_a,
        academic_year="2025/2026",
        date=timezone.now().date() - timedelta(days=1),
        start_time="09:00",
        end_time="12:00",
        break_minutes=0,
        total_minutes=180,
    )
    TimesheetEntry.objects.create(
        internship=internship_b,
        student=student_b,
        academic_year="2025/2026",
        date=timezone.now().date() - timedelta(days=1),
        start_time="09:00",
        end_time="12:00",
        break_minutes=0,
        total_minutes=180,
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.get("/api/timesheets/")
    assert resp.status_code == status.HTTP_200_OK
    results = resp.data.get("results", [])
    assert len(results) == 1


@pytest.mark.django_db
def test_director_timesheets_scope_prefers_enrollment_course_over_profile_course():
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    director = User.objects.create_user(username="dir_enr", email="dir_enr@escola.example", role="director", password="pass")
    course_a = Course.objects.create(name="A", code="AENR")
    course_b = Course.objects.create(name="B", code="BENR")
    _link_director_to_course(director, school_year, course_a)

    company = User.objects.create_user(username="comp_enr", email="comp_enr@company.com", role="company", password="pass")
    profile = CompanyProfile.objects.create(
        user=company,
        nif="100000001",
        legal_name="ACME",
        company_email="comp_enr@company.com",
        contact_name="Contact",
        contact_email="contact@company.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    CompanyCourse.objects.create(company=profile, course=course_a, is_active=True)
    student = User.objects.create_user(username="s_enr", email="s_enr@escola.example", role="student", password="pass")
    student_profile = StudentProfile.objects.create(user=student, course=course_b, curso=course_b.name, class_group="12X")

    internship = Internship.objects.create(
        company=profile,
        course=course_a,
        title="Stage A",
        description="Desc",
        slots=1,
        location="Porto",
        status=Internship.STATUS_ACTIVE,
        start_date=timezone.now().date() - timedelta(days=10),
        end_date=timezone.now().date() + timedelta(days=10),
    )
    InternshipAssignment.objects.create(
        enrollment=_enroll(student_profile, school_year, course_a),
        internship=internship,
        proposed_by=director,
    )
    TimesheetEntry.objects.create(
        internship=internship,
        student=student,
        academic_year="2025/2026",
        date=timezone.now().date() - timedelta(days=1),
        start_time="09:00",
        end_time="12:00",
        break_minutes=0,
        total_minutes=180,
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.get("/api/timesheets/")

    assert resp.status_code == status.HTTP_200_OK
    assert len(resp.data.get("results", [])) == 1


@pytest.mark.skip(
    reason=(
        "Legacy fallback to StudentProfile.course removed: scope now requires an "
        "explicit StudentEnrollment with class_group matching the director's "
        "OperationalGroupCourseDirectorAssignment."
    )
)
@pytest.mark.django_db
def test_director_timesheet_object_scope_falls_back_to_profile_course_when_no_enrollment():
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    director = User.objects.create_user(username="dir_fb", email="dir_fb@escola.example", role="director", password="pass")
    course_a = Course.objects.create(name="AFB", code="AFB")
    _link_director_to_course(director, school_year, course_a)

    company = User.objects.create_user(username="comp_fb", email="comp_fb@company.com", role="company", password="pass")
    profile = CompanyProfile.objects.create(
        user=company,
        nif="100000002",
        legal_name="ACME",
        company_email="comp_fb@company.com",
        contact_name="Contact",
        contact_email="contact@company.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    CompanyCourse.objects.create(company=profile, course=course_a, is_active=True)
    student = User.objects.create_user(username="s_fb", email="s_fb@escola.example", role="student", password="pass")
    student_profile = StudentProfile.objects.create(
        user=student,
        course=course_a,
        curso=course_a.name,
        class_group="12Y",
        school_year=school_year.code,
    )
    _enroll(student_profile, school_year, course_a)

    internship = Internship.objects.create(
        company=profile,
        course=course_a,
        title="Stage FB",
        description="Desc",
        slots=1,
        location="Porto",
        status=Internship.STATUS_ACTIVE,
        start_date=timezone.now().date() - timedelta(days=10),
        end_date=timezone.now().date() + timedelta(days=10),
    )
    entry = TimesheetEntry.objects.create(
        internship=internship,
        student=student,
        academic_year="2025/2026",
        date=timezone.now().date() - timedelta(days=1),
        start_time="09:00",
        end_time="12:00",
        break_minutes=0,
        total_minutes=180,
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.get(f"/api/timesheets/{entry.id}/")

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["id"] == str(entry.id)

