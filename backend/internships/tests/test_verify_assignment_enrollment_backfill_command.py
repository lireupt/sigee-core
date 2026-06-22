from datetime import date
from io import StringIO
from unittest import mock

import pytest
from django.core.management import call_command

from internships.models import Internship, InternshipAssignment
from users.models import CompanyProfile, Course, SchoolYear, StudentEnrollment, StudentProfile, User


def _mk_assignment(*, email: str):
    course = Course.objects.create(name=f"Course {email}", code=email.split("@")[0][:8].upper())
    student = User.objects.create_user(username=email.split("@")[0], email=email, role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)

    company_user = User.objects.create_user(
        username=f"comp_{student.id}",
        email=f"company_{student.id}@example.com",
        role="company",
        password="pass",
    )
    company = CompanyProfile.objects.create(
        user=company_user,
        nif=str(100000000 + student.id).zfill(9),
        legal_name=f"Company {student.id}",
        company_email=company_user.email,
        contact_name="Contact",
        contact_email=f"contact_{student.id}@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    internship = Internship.objects.create(
        company=company,
        course=course,
        title=f"Internship {student.id}",
        description="Desc",
        slots=1,
        location="Porto",
    )

    school_year = SchoolYear.objects.create(
        code=f"2025/2026-{student.id}",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_PLANNED,
    )
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
    )

    return InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
    )


@pytest.mark.django_db
def test_verify_assignment_enrollment_backfill_exit_zero_when_no_unresolved():
    _mk_assignment(email="ok1@escola.example")

    out = StringIO()
    call_command("verify_assignment_enrollment_backfill", stdout=out)
    output = out.getvalue()

    assert "total_assignments=1" in output
    assert "null_enrollment_count=0" in output
    assert "OK: all assignments have enrollment_id populated." in output


@pytest.mark.django_db
def test_verify_assignment_enrollment_backfill_exit_two_when_unresolved_exists():
    out = StringIO()

    fake_null_qs = mock.Mock()
    fake_null_qs.count.return_value = 2
    fake_null_qs.order_by.return_value.values_list.return_value = [
        "00000000-0000-0000-0000-000000000001",
        "00000000-0000-0000-0000-000000000002",
    ]

    by_year_qs = mock.Mock()
    by_year_qs.annotate.return_value.order_by.return_value = [
        {"enrollment__school_year__code": "2024/2025", "count": 1},
        {"enrollment__school_year__code": "2025/2026", "count": 1},
    ]
    by_student_qs = mock.Mock()
    by_student_qs.annotate.return_value.order_by.return_value = [
        {"student_id": 10, "count": 1},
        {"student_id": 11, "count": 1},
    ]
    fake_null_qs.values.side_effect = [by_year_qs, by_student_qs]

    with mock.patch("internships.management.commands.verify_assignment_enrollment_backfill.InternshipAssignment") as mocked_model:
        mocked_model.objects.count.return_value = 2
        mocked_model.objects.filter.return_value = fake_null_qs
        with pytest.raises(SystemExit) as exc:
            call_command("verify_assignment_enrollment_backfill", stdout=out)
    assert exc.value.code == 2

    output = out.getvalue()
    assert "total_assignments=2" in output
    assert "null_enrollment_count=2" in output
    assert "by_academic_year:" in output
    assert "2024/2025" in output
    assert "2025/2026" in output
    assert "top_students:" in output
    assert "sample_assignment_ids:" in output
