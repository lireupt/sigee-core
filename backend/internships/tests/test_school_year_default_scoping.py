from datetime import date, timedelta

import pytest
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import Internship, InternshipAssignment, TimesheetEntry
from tests.helpers.director_scope import (
    assign_director_to_course,
    assign_super_director_to_course,
    ensure_class_group,
)
from users.models import (
    CompanyCourse,
    CompanyProfile,
    Course,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    TechnicianCourse,
    User,
)


def _mk_school_year(code, start, end, status_value):
    return SchoolYear.objects.create(code=code, starts_on=start, ends_on=end, status=status_value)


def _mk_company(email, nif):
    user = User.objects.create_user(username=email.split("@")[0], email=email, role="company", password="pass")
    profile = CompanyProfile.objects.create(
        user=user,
        nif=nif,
        legal_name="ACME",
        company_email=email,
        contact_name="Contact",
        contact_email="contact@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    return user, profile


def _mk_internship(profile, course, status_value=Internship.STATUS_APPROVED):
    return Internship.objects.create(
        company=profile,
        course=course,
        title=f"Stage {course.code}",
        description="Desc",
        slots=1,
        location="Porto",
        status=status_value,
        start_date=timezone.now().date() - timedelta(days=10),
        end_date=timezone.now().date() + timedelta(days=10),
    )


def _mk_enrollment(student_profile, school_year, course, *, curricular_year=2):
    code = f"{curricular_year}A-{course.code}-{school_year.code}"
    cg = ensure_class_group(course, school_year=school_year, curricular_year=curricular_year, code=code)
    return StudentEnrollment.objects.create(
        student_profile=student_profile,
        school_year=school_year,
        course=course,
        class_group=code,
        class_group_ref=cg,
        curricular_year=curricular_year,
    )


def _link_super_director_to_course(super_director, school_year, course):
    return assign_super_director_to_course(
        super_director,
        course,
        group_name=f"Grupo {super_director.username}",
    )


def _link_director_to_course(director, school_year, course, *, curricular_year=2):
    return assign_director_to_course(
        director,
        course,
        school_year=school_year,
        curricular_year=curricular_year,
        class_group_code=f"{curricular_year}A-{course.code}-{school_year.code}",
        group_name=f"Grupo diretor {director.username} {school_year.code}",
    )


@pytest.mark.django_db
def test_assignments_list_defaults_to_active_school_year():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), "active")
    prev = _mk_school_year("2024/2025", date(2024, 9, 1), date(2025, 8, 31), "closed")

    director = User.objects.create_user(username="dir", email="dir@escola.example", role="director", password="pass")
    course = Course.objects.create(name="TIS", code="TIS")
    _link_director_to_course(director, active, course)
    _link_director_to_course(director, prev, course)

    _, company = _mk_company("comp@company.com", "123456789")
    CompanyCourse.objects.create(company=company, course=course, is_active=True)
    internship = _mk_internship(company, course)
    student = User.objects.create_user(username="stud", email="stud@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name, class_group="12A")
    InternshipAssignment.objects.create(
        internship=internship,
        enrollment=_mk_enrollment(profile, active, course),
        proposed_by=director,
    )
    InternshipAssignment.objects.create(
        internship=internship,
        enrollment=_mk_enrollment(profile, prev, course),
        proposed_by=director,
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.get("/api/assignments/")
    assert resp.status_code == status.HTTP_200_OK
    rows = resp.data.get("results", [])
    assert len(rows) == 1
    assert rows[0]["academic_year"] == "2025/2026"


@pytest.mark.django_db
def test_assignments_list_returns_requested_school_year():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), "active")
    prev = _mk_school_year("2024/2025", date(2024, 9, 1), date(2025, 8, 31), "closed")

    director = User.objects.create_user(username="dir_req", email="dir_req@escola.example", role="director", password="pass")
    course = Course.objects.create(name="REQ", code="REQ")
    _link_director_to_course(director, active, course)
    _link_director_to_course(director, prev, course)

    _, company = _mk_company("comp_req@company.com", "111111111")
    CompanyCourse.objects.create(company=company, course=course, is_active=True)
    internship = _mk_internship(company, course)
    student = User.objects.create_user(username="sreq", email="sreq@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name, class_group="12R")
    InternshipAssignment.objects.create(
        internship=internship,
        enrollment=_mk_enrollment(profile, active, course),
        proposed_by=director,
    )
    InternshipAssignment.objects.create(
        internship=internship,
        enrollment=_mk_enrollment(profile, prev, course),
        proposed_by=director,
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.get("/api/assignments/?school_year=2024/2025")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data.get("count") == 1
    assert resp.data["results"][0]["academic_year"] == "2024/2025"


@pytest.mark.django_db
def test_assignments_list_prefers_enrollment_school_year_over_legacy_academic_year():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), "active")
    prev = _mk_school_year("2024/2025", date(2024, 9, 1), date(2025, 8, 31), "closed")

    director = User.objects.create_user(username="dir_enr", email="dir_enr@escola.example", role="director", password="pass")
    course = Course.objects.create(name="ARC", code="ARC")
    _link_director_to_course(director, active, course)
    _link_director_to_course(director, prev, course)

    _, company = _mk_company("comp_enr@company.com", "222222222")
    CompanyCourse.objects.create(company=company, course=course, is_active=True)
    internship = _mk_internship(company, course)
    student = User.objects.create_user(username="senr", email="senr@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name, class_group="12E")
    active_enrollment = _mk_enrollment(profile, active, course)
    prev_enrollment = _mk_enrollment(profile, prev, course)
    active_assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=active_enrollment,
        proposed_by=director,
    )
    prev_assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=prev_enrollment,
        proposed_by=director,
    )

    client = APIClient()
    client.force_authenticate(director)

    default_resp = client.get("/api/assignments/")
    assert default_resp.status_code == status.HTTP_200_OK
    default_ids = [row["id"] for row in default_resp.data["results"]]
    assert default_ids == [str(active_assignment.id)]

    prev_resp = client.get("/api/assignments/?school_year=2024/2025")
    assert prev_resp.status_code == status.HTTP_200_OK
    prev_ids = [row["id"] for row in prev_resp.data["results"]]
    assert prev_ids == [str(prev_assignment.id)]


@pytest.mark.django_db
def test_assignments_list_invalid_school_year_returns_400():
    _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), "active")
    director = User.objects.create_user(username="dir_bad", email="dir_bad@escola.example", role="director", password="pass")
    client = APIClient()
    client.force_authenticate(director)
    resp = client.get("/api/assignments/?school_year=2099/2100")
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    fields = resp.data.get("error", {}).get("fields", {})
    assert "school_year" in fields


@pytest.mark.django_db
def test_cross_year_assignment_reads_follow_permanent_course_scope():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), "active")
    prev = _mk_school_year("2024/2025", date(2024, 9, 1), date(2025, 8, 31), "closed")

    director = User.objects.create_user(username="dir2", email="dir2@escola.example", role="director", password="pass")
    super_director = User.objects.create_user(
        username="sup",
        email="sup@escola.example",
        role="super_director",
        password="pass",
    )
    course = Course.objects.create(name="ENG", code="ENG")
    _link_super_director_to_course(super_director, prev, course)
    _link_director_to_course(director, active, course)
    _link_director_to_course(director, prev, course)

    _, company = _mk_company("comp2@company.com", "987654321")
    CompanyCourse.objects.create(company=company, course=course, is_active=True)
    internship = _mk_internship(company, course)
    student = User.objects.create_user(username="stud2", email="stud2@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name, class_group="12B")
    InternshipAssignment.objects.create(
        internship=internship,
        enrollment=_mk_enrollment(profile, prev, course),
        proposed_by=director,
    )

    # Coordination areas are permanent: both director and super-director keep
    # access to past-year assignments for the courses they coordinate.
    # Annual narrowing is enforced via the requested school_year filter on
    # the enrollments themselves.
    client = APIClient()
    client.force_authenticate(director)
    scoped_resp = client.get("/api/assignments/?school_year=2024/2025")
    assert scoped_resp.status_code == status.HTTP_200_OK
    assert scoped_resp.data.get("count") == 1

    client.force_authenticate(super_director)
    global_resp = client.get("/api/assignments/?school_year=2024/2025")
    assert global_resp.status_code == status.HTTP_200_OK
    assert global_resp.data.get("count") == 1


@pytest.mark.django_db
def test_assignment_object_endpoint_requires_matching_school_year_context():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), "active")
    _mk_school_year("2024/2025", date(2024, 9, 1), date(2025, 8, 31), "closed")

    director = User.objects.create_user(username="dir3", email="dir3@escola.example", role="director", password="pass")
    course = Course.objects.create(name="MEC", code="MEC")
    _link_director_to_course(director, active, course)

    _, company = _mk_company("comp3@company.com", "123123123")
    CompanyCourse.objects.create(company=company, course=course, is_active=True)
    internship = _mk_internship(company, course)
    student = User.objects.create_user(username="stud3", email="stud3@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name, class_group="12C")
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=_mk_enrollment(profile, active, course),
        proposed_by=director,
    )

    client = APIClient()
    client.force_authenticate(director)
    blocked = client.get(f"/api/assignments/{assignment.id}/?school_year=2024/2025")
    assert blocked.status_code == status.HTTP_404_NOT_FOUND

    allowed = client.get(f"/api/assignments/{assignment.id}/?school_year=2025/2026")
    assert allowed.status_code == status.HTTP_200_OK
    assert allowed.data["id"] == str(assignment.id)


@pytest.mark.django_db
def test_technician_timesheet_list_is_course_scoped_for_year():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), "active")

    technician = User.objects.create_user(
        username="tech",
        email="tech@escola.example",
        role="staff_technician",
        password="pass",
    )
    director = User.objects.create_user(username="dir4", email="dir4@escola.example", role="director", password="pass")
    course_a = Course.objects.create(name="A", code="A")
    course_b = Course.objects.create(name="B", code="B")
    TechnicianCourse.objects.create(technician=technician, course=course_a, school_year=active, is_active=True)

    _, company = _mk_company("comp4@company.com", "321321321")
    CompanyCourse.objects.create(company=company, course=course_a, is_active=True)
    CompanyCourse.objects.create(company=company, course=course_b, is_active=True)
    internship_a = _mk_internship(company, course_a, status_value=Internship.STATUS_ACTIVE)
    internship_b = _mk_internship(company, course_b, status_value=Internship.STATUS_ACTIVE)

    student_a = User.objects.create_user(username="sa", email="sa@escola.example", role="student", password="pass")
    student_b = User.objects.create_user(username="sb", email="sb@escola.example", role="student", password="pass")
    profile_a = StudentProfile.objects.create(user=student_a, course=course_a, curso=course_a.name, class_group="A1")
    profile_b = StudentProfile.objects.create(user=student_b, course=course_b, curso=course_b.name, class_group="B1")
    InternshipAssignment.objects.create(
        internship=internship_a,
        enrollment=_mk_enrollment(profile_a, active, course_a),
        proposed_by=director,
    )
    InternshipAssignment.objects.create(
        internship=internship_b,
        enrollment=_mk_enrollment(profile_b, active, course_b),
        proposed_by=director,
    )
    TimesheetEntry.objects.create(
        internship=internship_a,
        student=student_a,
        academic_year="2025/2026",
        date=timezone.now().date() - timedelta(days=1),
        start_time="09:00",
        end_time="10:00",
        break_minutes=0,
        total_minutes=60,
    )
    TimesheetEntry.objects.create(
        internship=internship_b,
        student=student_b,
        academic_year="2025/2026",
        date=timezone.now().date() - timedelta(days=1),
        start_time="09:00",
        end_time="10:00",
        break_minutes=0,
        total_minutes=60,
    )

    client = APIClient()
    client.force_authenticate(technician)
    resp = client.get("/api/timesheets/")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data.get("count") == 1
    assert resp.data["results"][0]["student"] == student_a.id


@pytest.mark.django_db
@override_settings(REQUIRE_ACTIVE_SCHOOL_YEAR=True)
def test_assignments_list_returns_400_when_no_active_school_year():
    today = timezone.localdate()
    SchoolYear.objects.create(
        code=f"{today.year}/{today.year + 1}",
        starts_on=today.replace(month=1, day=1),
        ends_on=today.replace(month=12, day=31),
        status=SchoolYear.STATUS_PLANNED,
    )
    director = User.objects.create_user(
        username="dir_no_active",
        email="dir_no_active@escola.example",
        role="director",
        password="pass",
    )
    client = APIClient()
    client.force_authenticate(director)
    resp = client.get("/api/assignments/")
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "school_year" in resp.data.get("error", {}).get("fields", {})
