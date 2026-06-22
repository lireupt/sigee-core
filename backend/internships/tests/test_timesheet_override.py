import pytest
from datetime import timedelta
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from users.models import (
    User,
    CompanyProfile,
    Course,
    StudentProfile,
    StudentEnrollment,
    CompanyCourse,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
)
from internships.models import Internship, InternshipAssignment, TimesheetEntry


def _link_super_director_to_course(super_director, course, school_year=None):
    school_year = school_year or SchoolYear.objects.filter(status=SchoolYear.STATUS_ACTIVE).first()
    if school_year is None:
        today = timezone.now().date()
        start_year = today.year if today.month >= 9 else today.year - 1
        school_year = SchoolYear.objects.create(
            code=f"{start_year}/{start_year + 1}",
            starts_on=today.replace(year=start_year, month=9, day=1),
            ends_on=today.replace(year=start_year + 1, month=7, day=31),
            status=SchoolYear.STATUS_ACTIVE,
        )
    group = OperationalGroup.objects.create(name=f"Grupo {super_director.username}", is_active=True)
    OperationalGroupMembership.objects.create(
        group=group,
        user=super_director,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    OperationalGroupCourse.objects.create(group=group, course=course)
    # Coordination areas no longer carry a school_year FK; expose the year
    # used to set up the scope as a non-persistent helper for legacy tests.
    group.school_year = school_year
    return group


@pytest.mark.django_db
def test_super_director_can_override_timesheet_entry():
    super_director = User.objects.create_user(
        username="sup", email="sup@escola.example", role="super_director", password="pass"
    )
    student = User.objects.create_user(
        username="stud", email="stud@escola.example", role="student", password="pass"
    )
    company = User.objects.create_user(
        username="comp", email="comp@company.com", role="company", password="pass"
    )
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
    course = Course.objects.create(name="TIS", code="TIS")
    group = _link_super_director_to_course(super_director, course)
    school_year = group.school_year
    student_profile = StudentProfile.objects.create(
        user=student,
        course=course,
        curso=course.name,
        class_group="12A",
        school_year=school_year.code,
    )
    CompanyCourse.objects.create(company=profile, course=course, is_active=True)

    internship = Internship.objects.create(
        company=profile,
        course=course,
        title="Stage",
        description="Desc",
        slots=1,
        location="Porto",
        status=Internship.STATUS_ACTIVE,
        start_date=timezone.now().date() - timedelta(days=10),
        end_date=timezone.now().date() + timedelta(days=10),
    )
    enrollment = StudentEnrollment.objects.create(
        student_profile=student_profile,
        school_year=school_year,
        course=course,
        class_group="12A",
        curricular_year=3,
    )
    InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=super_director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )

    client = APIClient()
    client.force_authenticate(super_director)

    payload = {
        "date": (timezone.now().date() - timedelta(days=1)).isoformat(),
        "start_time": "09:00",
        "end_time": "12:00",
        "break_minutes": 0,
        "notes": "Corrigido pelo Super DC",
        "override_note": "Aluno esqueceu",
        "internship": str(internship.id),
    }

    resp = client.post(
        f"/api/super/students/{student.id}/daily-summaries/override",
        payload,
        format="json",
    )
    assert resp.status_code == status.HTTP_200_OK

    entry = TimesheetEntry.objects.get(id=resp.data["id"])
    assert entry.source == TimesheetEntry.SOURCE_SUPER_OVERRIDE
    assert entry.created_by == super_director
    assert entry.updated_by == super_director
    assert entry.override_note == "Aluno esqueceu"
    assert entry.override_at is not None


@pytest.mark.django_db
def test_director_cannot_override_timesheet_entry():
    director = User.objects.create_user(
        username="dir", email="dir@escola.example", role="director", password="pass"
    )
    student = User.objects.create_user(
        username="stud2", email="stud2@escola.example", role="student", password="pass"
    )
    client = APIClient()
    client.force_authenticate(director)

    resp = client.post(
        f"/api/super/students/{student.id}/daily-summaries/override",
        {"date": timezone.now().date().isoformat(), "start_time": "09:00", "end_time": "10:00"},
        format="json",
    )
    assert resp.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_director_cannot_approve_legacy_timesheet_entry():
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=timezone.now().date().replace(month=9, day=1),
        ends_on=timezone.now().date().replace(year=timezone.now().date().year + 1, month=7, day=31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="TIS", code="TIS-LEG")
    director = User.objects.create_user(
        username="dir_legacy_review", email="dir_legacy_review@escola.example", role="director", password="pass"
    )
    group = OperationalGroup.objects.create(name="Grupo dir legacy", is_active=True)
    OperationalGroupMembership.objects.create(
        group=group,
        user=director,
        role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
    )
    OperationalGroupCourse.objects.create(group=group, course=course)
    student = User.objects.create_user(
        username="stud_legacy_review", email="stud_legacy_review@escola.example", role="student", password="pass"
    )
    company_user = User.objects.create_user(
        username="comp_legacy_review", email="comp_legacy_review@company.com", role="company", password="pass"
    )
    company = CompanyProfile.objects.create(
        user=company_user,
        nif="111222334",
        legal_name="Legacy Review",
        company_email="comp_legacy_review@company.com",
        contact_name="Contact",
        contact_email="contact@company.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    CompanyCourse.objects.create(company=company, course=course, is_active=True)
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        class_group="A",
        curricular_year=3,
    )
    internship = Internship.objects.create(
        company=company,
        course=course,
        title="Legacy Review",
        description="Desc",
        slots=1,
        location="Porto",
        status=Internship.STATUS_ACTIVE,
        start_date=timezone.now().date() - timedelta(days=10),
        end_date=timezone.now().date() + timedelta(days=10),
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
        academic_year=school_year.code,
        date=timezone.now().date(),
        start_time="09:00",
        end_time="10:00",
        break_minutes=0,
        total_minutes=60,
        status=TimesheetEntry.STATUS_SUBMITTED,
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.post(f"/api/timesheets/{entry.id}/approve/", HTTP_X_ACTING_CONTEXT="director")
    assert resp.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_technician_cannot_override_timesheet_entry():
    technician = User.objects.create_user(
        username="tech", email="tech@escola.example", role="staff_technician", password="pass"
    )
    student = User.objects.create_user(
        username="stud3", email="stud3@escola.example", role="student", password="pass"
    )
    client = APIClient()
    client.force_authenticate(technician)

    resp = client.post(
        f"/api/super/students/{student.id}/daily-summaries/override",
        {"date": timezone.now().date().isoformat(), "start_time": "09:00", "end_time": "10:00"},
        format="json",
    )
    assert resp.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_override_date_outside_window_rejected():
    super_director = User.objects.create_user(
        username="sup2", email="sup2@escola.example", role="super_director", password="pass"
    )
    student = User.objects.create_user(
        username="stud4", email="stud4@escola.example", role="student", password="pass"
    )
    company = User.objects.create_user(
        username="comp2", email="comp2@company.com", role="company", password="pass"
    )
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
    course = Course.objects.create(name="TIS", code="TIS")
    group = _link_super_director_to_course(super_director, course)
    school_year = group.school_year
    student_profile = StudentProfile.objects.create(
        user=student,
        course=course,
        curso=course.name,
        class_group="12A",
        school_year=school_year.code,
    )
    CompanyCourse.objects.create(company=profile, course=course, is_active=True)

    internship = Internship.objects.create(
        company=profile,
        course=course,
        title="Stage",
        description="Desc",
        slots=1,
        location="Porto",
        status=Internship.STATUS_ACTIVE,
        start_date=timezone.now().date() - timedelta(days=60),
        end_date=timezone.now().date() + timedelta(days=60),
    )
    enrollment = StudentEnrollment.objects.create(
        student_profile=student_profile,
        school_year=school_year,
        course=course,
        class_group="12A",
        curricular_year=3,
    )
    InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=super_director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )

    client = APIClient()
    client.force_authenticate(super_director)

    payload = {
        "date": (timezone.now().date() - timedelta(days=30)).isoformat(),
        "start_time": "09:00",
        "end_time": "10:00",
        "internship": str(internship.id),
    }

    resp = client.post(
        f"/api/super/students/{student.id}/daily-summaries/override",
        payload,
        format="json",
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "janela" in str(resp.data).lower()


@pytest.mark.django_db
def test_super_director_cannot_override_using_assignment_from_another_year():
    super_director = User.objects.create_user(
        username="sup_year", email="sup_year@escola.example", role="super_director", password="pass"
    )
    student = User.objects.create_user(
        username="stud_year", email="stud_year@escola.example", role="student", password="pass"
    )
    company = User.objects.create_user(
        username="comp_year", email="comp_year@company.com", role="company", password="pass"
    )
    profile = CompanyProfile.objects.create(
        user=company,
        nif="987654322",
        legal_name="ACME Year",
        company_email="comp_year@company.com",
        contact_name="Contact",
        contact_email="contact@company.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    current_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=timezone.now().date().replace(month=9, day=1),
        ends_on=timezone.now().date().replace(year=timezone.now().date().year + 1, month=7, day=31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    old_year = SchoolYear.objects.create(
        code="2024/2025",
        starts_on=timezone.now().date().replace(year=timezone.now().date().year - 1, month=9, day=1),
        ends_on=timezone.now().date().replace(month=7, day=31),
        status=SchoolYear.STATUS_CLOSED,
    )
    course = Course.objects.create(name="TIS", code="TIS")
    group = OperationalGroup.objects.create(name="Grupo year", is_active=True)
    OperationalGroupMembership.objects.create(
        group=group,
        user=super_director,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    OperationalGroupCourse.objects.create(group=group, course=course)
    student_profile = StudentProfile.objects.create(
        user=student,
        course=course,
        curso=course.name,
        class_group="12A",
        school_year=old_year.code,
    )
    CompanyCourse.objects.create(company=profile, course=course, is_active=True)
    internship = Internship.objects.create(
        company=profile,
        course=course,
        title="Stage Year",
        description="Desc",
        slots=1,
        location="Porto",
        status=Internship.STATUS_ACTIVE,
        start_date=timezone.now().date() - timedelta(days=10),
        end_date=timezone.now().date() + timedelta(days=10),
    )
    old_enrollment = StudentEnrollment.objects.create(
        student_profile=student_profile,
        school_year=old_year,
        course=course,
        class_group="12A",
        curricular_year=3,
    )
    InternshipAssignment.objects.create(
        internship=internship,
        enrollment=old_enrollment,
        proposed_by=super_director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )

    client = APIClient()
    client.force_authenticate(super_director)
    resp = client.post(
        f"/api/super/students/{student.id}/daily-summaries/override",
        {
            "academic_year": current_year.code,
            "date": (timezone.now().date() - timedelta(days=1)).isoformat(),
            "start_time": "09:00",
            "end_time": "12:00",
            "break_minutes": 0,
            "notes": "Tentativa",
            "override_note": "Ano errado",
        },
        format="json",
    )

    # Super-directors are globally scoped, so this is rejected at internship
    # resolution (no assignment exists in the requested year), not as a 403.
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "internship" in resp.data["error"]["fields"]
