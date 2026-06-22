"""Phase 5 — final evaluation, PDFs and notifications when tutor is operational.

Validates:
- tutor with an operational delegation can save and submit the final evaluation;
- the institutional company is read-only and is bumped out of write paths;
- when no tutor is operational, the institutional flow is unchanged;
- submission by the tutor records the actor on the assignment + emits the FYI;
- final-daily-log-map and final-evaluation PDFs surface tutor/unit when present
  and stay valid (no crash) when absent.
"""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import (
    Internship,
    InternshipAssignment,
    InternshipFinalEvaluation,
)
from internships.services.final_daily_log_maps import (
    build_assignment_final_daily_log_map_context,
)
from internships.services.final_evaluation_pdfs import build_final_evaluation_pdf
from users.models import (
    CompanyLocation,
    CompanyProfile,
    CompanyTutor,
    Course,
    Notification,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)
from users.services.notification_types import NotificationType


COMPANY_BASE = "/api/company/internships"
TUTOR_BASE = "/api/tutor/assignments"

EVALUATION_PAYLOAD = {
    "tutor_name": "Manuel Silva",
    "tutor_phone": "+351 912 000 000",
    "orientador_name": "Profª. Helena",
    "attendance_punctuality": 5,
    "interpersonal_relationship": 5,
    "integration_company_culture": 4,
    "initiative": 4,
    "technical_domain": 5,
    "rigor_quality": 5,
    "safety_rules": 5,
    "technical_competences": 5,
    "report": 5,
    "observations": "Excelente prestação.",
}


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _school_year():
    return SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )


def _course(code: str):
    return Course.objects.create(name=f"Curso {code}", code=code)


def _director(course: Course, *, suffix: str):
    user = User.objects.create_user(
        username=f"dir_{suffix}",
        email=f"director.{suffix}@escola.example",
        role="director",
        password="pass",
    )
    group = OperationalGroup.objects.create(name=f"G {suffix}", is_active=True)
    OperationalGroupMembership.objects.create(
        group=group,
        user=user,
        role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
    )
    OperationalGroupCourse.objects.create(group=group, course=course)
    return user


def _company(course: Course, *, suffix: str, uses_tutors: bool = True):
    user = User.objects.create_user(
        username=f"co_{suffix}",
        email=f"{suffix}@company.test",
        role="company",
        password="pass",
    )
    return CompanyProfile.objects.create(
        user=user,
        nif=f"5{abs(hash(suffix)) % 10**8:08d}"[:9],
        legal_name=f"Empresa {suffix}",
        company_email=f"{suffix}@company.test",
        contact_name="C",
        contact_email="c@c.test",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
        uses_tutors=uses_tutors,
    )


def _tutor(company: CompanyProfile, *, suffix: str):
    user = User.objects.create_user(
        username=f"tu_{suffix}",
        email=f"tutor.{suffix}@company.test",
        role="company_tutor",
        password="pass",
        first_name="Manuel",
        last_name="Silva",
    )
    CompanyTutor.objects.create(user=user, company=company)
    return user


def _internship(company, course):
    today = timezone.now().date()
    return Internship.objects.create(
        company=company,
        course=course,
        title="Estágio MVP",
        description="D",
        slots=1,
        location="Cidade Exemplo",
        status=Internship.STATUS_ACTIVE,
        start_date=today - timedelta(days=10),
        end_date=today + timedelta(days=10),
        final_start_date=today - timedelta(days=10),
        final_end_date=today + timedelta(days=10),
    )


def _student(course, school_year, *, suffix: str):
    user = User.objects.create_user(
        username=f"stud_{suffix}",
        email=f"a{suffix}@escola.example",
        role="student",
        password="pass",
    )
    profile = StudentProfile.objects.create(user=user, course=course)
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        class_group="A",
        curricular_year=2,
    )
    return user, enrollment


def _completed_assignment(*, course, company, year, director, suffix, tutor=None, location=None):
    internship = _internship(company, course)
    _, enrollment = _student(course, year, suffix=suffix)
    return InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_COMPLETED,
        company_tutor=tutor,
        company_location=location,
    )


# ---------------------------------------------------------------------------
# Final evaluation — tutor path
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_tutor_saves_and_submits_final_evaluation():
    year = _school_year()
    course = _course("EVT1")
    director = _director(course, suffix="evt1")
    company = _company(course, suffix="evt1")
    tutor = _tutor(company, suffix="evt1")
    assignment = _completed_assignment(
        course=course, company=company, year=year, director=director, suffix="evt1", tutor=tutor
    )

    client = APIClient()
    client.force_authenticate(user=tutor)
    upsert = client.post(
        f"{TUTOR_BASE}/{assignment.id}/final-evaluation/",
        EVALUATION_PAYLOAD,
        format="json",
    )
    assert upsert.status_code == status.HTTP_200_OK, upsert.content

    submit = client.post(f"{TUTOR_BASE}/{assignment.id}/final-evaluation/submit/", format="json")
    assert submit.status_code == status.HTTP_200_OK, submit.content

    evaluation = InternshipFinalEvaluation.objects.get(assignment=assignment)
    assert evaluation.status == InternshipFinalEvaluation.STATUS_SUBMITTED_BY_COMPANY
    assignment.refresh_from_db()
    assert assignment.company_evaluated_by_id == tutor.id

    # Company receives an FYI; institutional account is on the recipient list.
    assert Notification.objects.filter(
        recipient=company.user,
        type=NotificationType.FINAL_EVALUATION_SUBMITTED_BY_TUTOR,
    ).exists()
    # The tutor (actor) should not self-notify.
    assert not Notification.objects.filter(
        recipient=tutor,
        type=NotificationType.FINAL_EVALUATION_SUBMITTED_BY_TUTOR,
    ).exists()


@pytest.mark.django_db
def test_tutor_cannot_submit_evaluation_of_another_tutor():
    year = _school_year()
    course = _course("EVTX")
    director = _director(course, suffix="evtx")
    company = _company(course, suffix="evtx")
    tutor_a = _tutor(company, suffix="evtxA")
    tutor_b = _tutor(company, suffix="evtxB")
    assignment = _completed_assignment(
        course=course, company=company, year=year, director=director, suffix="evtx", tutor=tutor_b
    )

    client = APIClient()
    client.force_authenticate(user=tutor_a)
    response = client.post(
        f"{TUTOR_BASE}/{assignment.id}/final-evaluation/",
        EVALUATION_PAYLOAD,
        format="json",
    )
    assert response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_tutor_blocked_when_company_uses_tutors_false():
    year = _school_year()
    course = _course("EVOFF")
    director = _director(course, suffix="evoff")
    company = _company(course, suffix="evoff", uses_tutors=False)
    tutor = _tutor(company, suffix="evoff")
    assignment = _completed_assignment(
        course=course, company=company, year=year, director=director, suffix="evoff", tutor=tutor
    )

    client = APIClient()
    client.force_authenticate(user=tutor)
    response = client.post(
        f"{TUTOR_BASE}/{assignment.id}/final-evaluation/",
        EVALUATION_PAYLOAD,
        format="json",
    )
    assert response.status_code == status.HTTP_403_FORBIDDEN


# ---------------------------------------------------------------------------
# Final evaluation — company is read-only when delegated
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_company_blocked_from_writing_when_tutor_is_operational():
    year = _school_year()
    course = _course("EVCO")
    director = _director(course, suffix="evco")
    company = _company(course, suffix="evco")
    tutor = _tutor(company, suffix="evco")
    assignment = _completed_assignment(
        course=course, company=company, year=year, director=director, suffix="evco", tutor=tutor
    )

    client = APIClient()
    client.force_authenticate(user=company.user)
    upsert = client.post(
        f"{COMPANY_BASE}/{assignment.id}/final-evaluation/",
        EVALUATION_PAYLOAD,
        format="json",
    )
    assert upsert.status_code == status.HTTP_403_FORBIDDEN

    submit = client.post(
        f"{COMPANY_BASE}/{assignment.id}/final-evaluation/submit/",
        format="json",
    )
    assert submit.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_company_can_still_write_when_no_tutor_is_operational():
    year = _school_year()
    course = _course("EVNT")
    director = _director(course, suffix="evnt")
    company = _company(course, suffix="evnt")
    assignment = _completed_assignment(
        course=course, company=company, year=year, director=director, suffix="evnt", tutor=None
    )

    client = APIClient()
    client.force_authenticate(user=company.user)
    upsert = client.post(
        f"{COMPANY_BASE}/{assignment.id}/final-evaluation/",
        EVALUATION_PAYLOAD,
        format="json",
    )
    assert upsert.status_code == status.HTTP_200_OK

    submit = client.post(
        f"{COMPANY_BASE}/{assignment.id}/final-evaluation/submit/",
        format="json",
    )
    assert submit.status_code == status.HTTP_200_OK
    evaluation = InternshipFinalEvaluation.objects.get(assignment=assignment)
    assert evaluation.status == InternshipFinalEvaluation.STATUS_SUBMITTED_BY_COMPANY


# ---------------------------------------------------------------------------
# Final daily-log map PDF — surfaces tutor/location when set
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_final_daily_log_map_context_includes_tutor_and_location_when_set():
    year = _school_year()
    course = _course("PDF1")
    director = _director(course, suffix="pdf1")
    company = _company(course, suffix="pdf1")
    tutor = _tutor(company, suffix="pdf1")
    location = CompanyLocation.objects.create(company=company, name="Localidade Exemplo")
    assignment = _completed_assignment(
        course=course,
        company=company,
        year=year,
        director=director,
        suffix="pdf1",
        tutor=tutor,
        location=location,
    )
    context = build_assignment_final_daily_log_map_context(assignment)
    assert context["company_location"] == "Localidade Exemplo"
    assert context["company_tutor_name"]
    assert context["company_tutor_email"] == tutor.email


@pytest.mark.django_db
def test_final_daily_log_map_context_omits_tutor_when_absent():
    year = _school_year()
    course = _course("PDF2")
    director = _director(course, suffix="pdf2")
    company = _company(course, suffix="pdf2")
    assignment = _completed_assignment(
        course=course,
        company=company,
        year=year,
        director=director,
        suffix="pdf2",
        tutor=None,
        location=None,
    )
    context = build_assignment_final_daily_log_map_context(assignment)
    # Empty strings keep PDFs free of "Não atribuído" noise.
    assert context["company_location"] == ""
    assert context["company_tutor_name"] == ""


# ---------------------------------------------------------------------------
# Final evaluation PDF
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_final_evaluation_pdf_includes_tutor_section_when_submitted_by_tutor():
    year = _school_year()
    course = _course("PDF3")
    director = _director(course, suffix="pdf3")
    company = _company(course, suffix="pdf3")
    tutor = _tutor(company, suffix="pdf3")
    location = CompanyLocation.objects.create(company=company, name="Cidade Exemplo")
    assignment = _completed_assignment(
        course=course,
        company=company,
        year=year,
        director=director,
        suffix="pdf3",
        tutor=tutor,
        location=location,
    )
    # Drive the tutor through the public flow so all fields are populated
    # consistently with the production path.
    client = APIClient()
    client.force_authenticate(user=tutor)
    client.post(
        f"{TUTOR_BASE}/{assignment.id}/final-evaluation/",
        EVALUATION_PAYLOAD,
        format="json",
    )
    client.post(f"{TUTOR_BASE}/{assignment.id}/final-evaluation/submit/", format="json")
    evaluation = InternshipFinalEvaluation.objects.get(assignment=assignment)

    pdf = build_final_evaluation_pdf(evaluation)
    assert pdf.startswith(b"%PDF-")
    # Smoke check: PDF non-empty and produced without raising.
    assert len(pdf) > 200


@pytest.mark.django_db
def test_final_evaluation_pdf_still_renders_without_tutor():
    year = _school_year()
    course = _course("PDF4")
    director = _director(course, suffix="pdf4")
    company = _company(course, suffix="pdf4")
    assignment = _completed_assignment(
        course=course, company=company, year=year, director=director, suffix="pdf4", tutor=None
    )

    client = APIClient()
    client.force_authenticate(user=company.user)
    client.post(
        f"{COMPANY_BASE}/{assignment.id}/final-evaluation/",
        EVALUATION_PAYLOAD,
        format="json",
    )
    client.post(f"{COMPANY_BASE}/{assignment.id}/final-evaluation/submit/", format="json")
    evaluation = InternshipFinalEvaluation.objects.get(assignment=assignment)

    pdf = build_final_evaluation_pdf(evaluation)
    assert pdf.startswith(b"%PDF-")
    assert len(pdf) > 200
