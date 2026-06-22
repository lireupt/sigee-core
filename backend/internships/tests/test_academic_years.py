from datetime import date

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from tests.helpers.director_scope import assign_director_to_course, ensure_class_group
from users.models import (
    User,
    CompanyProfile,
    Course,
    StudentProfile,
    StudentEnrollment,
    SchoolYear,
    CompanyCourse,
    DirectorProfile,
)
from internships.models import Internship, InternshipAssignment, InternshipDailyLogEntry, TimesheetEntry, CourseYearRequirement


@pytest.mark.django_db
def test_timesheet_progress_per_academic_year():
    year_1 = SchoolYear.objects.create(
        code="2024/2025",
        starts_on=date(2024, 9, 1),
        ends_on=date(2025, 8, 31),
        status=SchoolYear.STATUS_CLOSED,
    )
    year_2 = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    director = User.objects.create_user(username="dir", email="dir@example.com", role="director", password="pass")
    student = User.objects.create_user(username="stud", email="stud@example.com", role="student", password="pass")
    company = User.objects.create_user(username="comp", email="comp@example.com", role="company", password="pass")
    CompanyProfile.objects.create(
        user=company,
        nif="123456789",
        legal_name="ACME",
        company_email="comp@example.com",
        contact_name="Contact",
        contact_email="contact@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )

    course = Course.objects.create(name="TIS", code="TIS")
    DirectorProfile.objects.create(user=director)
    for year in [year_1, year_2]:
        assign_director_to_course(
            director,
            course,
            school_year=year,
            curricular_year=2,
            class_group_code=f"2A-{course.code}-{year.code}",
        )
    StudentProfile.objects.create(user=student, course=course, curso=course.name, class_group="12A")
    CompanyCourse.objects.create(company=company.company_profile, course=course, is_active=True)

    CourseYearRequirement.objects.create(course=course, academic_year="2024/2025", required_minutes=200 * 60)
    CourseYearRequirement.objects.create(course=course, academic_year="2025/2026", required_minutes=300 * 60)

    internship_1 = Internship.objects.create(
        company=company.company_profile,
        course=course,
        title="Stage 1",
        description="Desc",
        slots=1,
        location="Porto",
        status=Internship.STATUS_ACTIVE,
        start_date="2024-10-01",
        end_date="2025-06-30",
    )
    internship_2 = Internship.objects.create(
        company=company.company_profile,
        course=course,
        title="Stage 2",
        description="Desc",
        slots=1,
        location="Porto",
        status=Internship.STATUS_ACTIVE,
        start_date="2025-10-01",
        end_date="2026-06-30",
    )
    profile = StudentProfile.objects.get(user=student)
    cg1 = ensure_class_group(course, school_year=year_1, curricular_year=2, code=f"2A-{course.code}-{year_1.code}")
    cg2 = ensure_class_group(course, school_year=year_2, curricular_year=2, code=f"2A-{course.code}-{year_2.code}")
    enrollment_1 = StudentEnrollment.objects.create(student_profile=profile, school_year=year_1, course=course, class_group=cg1.code, class_group_ref=cg1, curricular_year=2)
    enrollment_2 = StudentEnrollment.objects.create(student_profile=profile, school_year=year_2, course=course, class_group=cg2.code, class_group_ref=cg2, curricular_year=2)
    InternshipAssignment.objects.create(
        internship=internship_1,
        enrollment=enrollment_1,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    InternshipAssignment.objects.create(
        internship=internship_2,
        enrollment=enrollment_2,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )

    client = APIClient()
    client.force_authenticate(user=student)

    resp1 = client.post(
        "/api/timesheets/",
        {
            "internship": str(internship_1.id),
            "date": "2024-10-10",
            "start_time": "09:00",
            "end_time": "12:00",
            "break_minutes": 0,
            "academic_year": "2024/2025",
        },
        format="json",
    )
    assert resp1.status_code == status.HTTP_400_BAD_REQUEST

    resp2 = client.post(
        "/api/timesheets/",
        {
            "internship": str(internship_2.id),
            "date": "2025-11-10",
            "start_time": "09:00",
            "end_time": "14:00",
            "break_minutes": 0,
            "academic_year": "2025/2026",
        },
        format="json",
    )
    assert resp2.status_code == status.HTTP_201_CREATED
    assert TimesheetEntry.objects.count() == 1

    before_progress_count = TimesheetEntry.objects.count()
    progress = client.get("/api/timesheets/progress/")
    assert progress.status_code == status.HTTP_200_OK
    assert TimesheetEntry.objects.count() == before_progress_count
    by_year = {row["academic_year"]: row for row in progress.data}
    assert by_year["2024/2025"]["required_minutes"] == 200 * 60
    assert by_year["2025/2026"]["required_minutes"] == 300 * 60

    client.force_authenticate(user=director)
    progress_dc = client.get(f"/api/timesheets/progress/?student_id={student.id}")
    assert progress_dc.status_code == status.HTTP_200_OK
    assert {row["academic_year"] for row in progress_dc.data} == {"2024/2025", "2025/2026"}


@pytest.mark.django_db
def test_timesheet_progress_prefers_enrollment_course_over_profile_course():
    year_1 = SchoolYear.objects.create(
        code="2024/2025",
        starts_on=date(2024, 9, 1),
        ends_on=date(2025, 8, 31),
        status=SchoolYear.STATUS_CLOSED,
    )
    year_2 = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    student = User.objects.create_user(username="stud_pref", email="stud_pref@example.com", role="student", password="pass")
    company = User.objects.create_user(username="comp_pref", email="comp_pref@example.com", role="company", password="pass")
    CompanyProfile.objects.create(
        user=company,
        nif="123456780",
        legal_name="ACME",
        company_email="comp_pref@example.com",
        contact_name="Contact",
        contact_email="contact_pref@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )

    profile_course = Course.objects.create(name="Perfil", code="PERFC")
    enrollment_course_1 = Course.objects.create(name="Hist1", code="HIST1")
    enrollment_course_2 = Course.objects.create(name="Hist2", code="HIST2")
    StudentProfile.objects.create(user=student, course=profile_course, curso=profile_course.name, class_group="12A")
    CompanyCourse.objects.create(company=company.company_profile, course=enrollment_course_1, is_active=True)
    CompanyCourse.objects.create(company=company.company_profile, course=enrollment_course_2, is_active=True)

    CourseYearRequirement.objects.create(course=profile_course, academic_year="2024/2025", required_minutes=999)
    CourseYearRequirement.objects.create(course=profile_course, academic_year="2025/2026", required_minutes=999)
    CourseYearRequirement.objects.create(course=enrollment_course_1, academic_year="2024/2025", required_minutes=100 * 60)
    CourseYearRequirement.objects.create(course=enrollment_course_2, academic_year="2025/2026", required_minutes=200 * 60)

    internship_1 = Internship.objects.create(
        company=company.company_profile,
        course=enrollment_course_1,
        title="Stage 1",
        description="Desc",
        slots=1,
        location="Porto",
        status=Internship.STATUS_ACTIVE,
        start_date="2024-10-01",
        end_date="2025-06-30",
    )
    internship_2 = Internship.objects.create(
        company=company.company_profile,
        course=enrollment_course_2,
        title="Stage 2",
        description="Desc",
        slots=1,
        location="Porto",
        status=Internship.STATUS_ACTIVE,
        start_date="2025-10-01",
        end_date="2026-06-30",
    )
    profile = StudentProfile.objects.get(user=student)
    enrollment_1 = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=year_1,
        course=enrollment_course_1,
        class_group="A",
        curricular_year=1,
    )
    enrollment_2 = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=year_2,
        course=enrollment_course_2,
        class_group="B",
        curricular_year=2,
    )
    InternshipAssignment.objects.create(
        internship=internship_1,
        enrollment=enrollment_1,
        proposed_by=student,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    InternshipAssignment.objects.create(
        internship=internship_2,
        enrollment=enrollment_2,
        proposed_by=student,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )

    TimesheetEntry.objects.create(
        internship=internship_2,
        student=student,
        academic_year="2025/2026",
        date=date(2025, 11, 10),
        start_time="09:00",
        end_time="11:00",
        break_minutes=0,
        total_minutes=120,
    )

    client = APIClient()
    client.force_authenticate(user=student)
    progress = client.get("/api/timesheets/progress/")

    assert progress.status_code == status.HTTP_200_OK
    by_year = {row["academic_year"]: row for row in progress.data}
    assert by_year["2024/2025"]["required_minutes"] == 100 * 60
    assert by_year["2024/2025"]["course_name"] == enrollment_course_1.name
    assert by_year["2025/2026"]["required_minutes"] == 200 * 60
    assert by_year["2025/2026"]["course_name"] == enrollment_course_2.name


@pytest.mark.django_db
def test_timesheet_progress_uses_daily_log_hours_when_no_timesheet_entries_exist():
    year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    director = User.objects.create_user(username="dir_dl_prog", email="dir_dl_prog@example.com", role="director", password="pass")
    student = User.objects.create_user(username="stud_dl_prog", email="stud_dl_prog@example.com", role="student", password="pass")
    company = User.objects.create_user(username="comp_dl_prog", email="comp_dl_prog@example.com", role="company", password="pass")
    CompanyProfile.objects.create(
        user=company,
        nif="123450001",
        legal_name="ACME",
        company_email="comp_dl_prog@example.com",
        contact_name="Contact",
        contact_email="contact_dl_prog@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )

    course = Course.objects.create(name="TIS DL", code="TISDL")
    DirectorProfile.objects.create(user=director)
    assign_director_to_course(
        director,
        course,
        school_year=year,
        curricular_year=2,
        class_group_code=f"2A-{course.code}",
    )
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name, class_group="12A")
    CompanyCourse.objects.create(company=company.company_profile, course=course, is_active=True)
    CourseYearRequirement.objects.create(course=course, academic_year="2025/2026", required_minutes=12 * 60)

    internship = Internship.objects.create(
        company=company.company_profile,
        course=course,
        school_year=year,
        title="Stage DL",
        description="Desc",
        slots=1,
        location="Porto",
        status=Internship.STATUS_ACTIVE,
        start_date=date(2025, 10, 1),
        end_date=date(2026, 6, 30),
        required_total_minutes=12 * 60,
    )
    cg = ensure_class_group(course, school_year=year, curricular_year=2, code=f"2A-{course.code}")
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=year,
        course=course,
        class_group=cg.code,
        class_group_ref=cg,
        curricular_year=2,
    )
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=date(2025, 10, 2),
        hours=7,
        activities_summary="Revisao teste",
        status=InternshipDailyLogEntry.STATUS_APPROVED,
        reviewed_by=director,
    )
    assignment.daily_log.recalculate_hours()

    client = APIClient()
    client.force_authenticate(user=student)
    progress = client.get("/api/timesheets/progress/")

    assert progress.status_code == status.HTTP_200_OK
    by_year = {row["academic_year"]: row for row in progress.data}
    assert by_year["2025/2026"]["total_minutes"] == 420
    assert by_year["2025/2026"]["required_minutes"] == 12 * 60
