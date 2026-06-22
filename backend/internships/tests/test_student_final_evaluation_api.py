import zipfile
from datetime import date
from io import BytesIO

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import InternshipFinalEvaluation
from internships.tests.test_final_daily_log_map_api import (
    _link_user_to_course,
    _mark_assignment_completed,
    _mk_assignment_scope,
)
from users.models import Course, SchoolYear, User


def _active_year(code_suffix="A"):
    return SchoolYear.objects.create(
        code=f"2053/2054-{code_suffix}",
        starts_on=date(2053, 9, 1),
        ends_on=date(2054, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )


def _payload(**overrides):
    payload = {
        "tutor_name": "Tutor Empresa",
        "tutor_phone": "912345678",
        "orientador_name": "Prof. Orientador",
        "attendance_punctuality": 10,
        "interpersonal_relationship": 12,
        "integration_company_culture": 13,
        "initiative": 15,
        "technical_domain": 10,
        "rigor_quality": 11,
        "safety_rules": 12,
        "technical_competences": 13,
        "report": 14,
        "observations": "Observações finais.",
    }
    payload.update(overrides)
    return payload


def _mk_completed_assignment(slug="student_eval"):
    school_year = _active_year(slug[-1])
    course = Course.objects.create(name="Informatica", code=f"IFE{slug[-1]}")
    director = User.objects.create_user(
        username=f"dir_{slug}",
        email=f"dir_{slug}@escola.example",
        role="director",
        password="pass",
    )
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug=slug, course=course, school_year=school_year, director=director)
    _mark_assignment_completed(assignment)
    return school_year, course, director, assignment


def _create_evaluation(assignment, director, *, status_value=InternshipFinalEvaluation.STATUS_FINALIZED):
    now = timezone.now()
    return InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        status=status_value,
        company_submitted_at=now,
        reviewed_at=now if status_value == InternshipFinalEvaluation.STATUS_FINALIZED else None,
        reviewed_by=director if status_value == InternshipFinalEvaluation.STATUS_FINALIZED else None,
        finalized_at=now if status_value == InternshipFinalEvaluation.STATUS_FINALIZED else None,
        **_payload(),
    )


def _detail_url(assignment):
    return f"/api/assignments/{assignment.id}/final-evaluation/"


def _pdf_url(assignment):
    return f"/api/assignments/{assignment.id}/final-evaluation.pdf"


@pytest.mark.django_db
def test_student_can_read_and_download_own_finalized_final_evaluation():
    _school_year, _course, director, assignment = _mk_completed_assignment("student_eval_1")
    evaluation = _create_evaluation(assignment, director)

    client = APIClient()
    client.force_authenticate(assignment.enrollment.student_profile.user)

    detail = client.get(_detail_url(assignment))
    assert detail.status_code == status.HTTP_200_OK
    assert detail.data["id"] == str(evaluation.id)
    assert detail.data["status"] == InternshipFinalEvaluation.STATUS_FINALIZED
    assert detail.data["final_grade"] == "12.20"
    assert detail.data["pdf_url"].endswith(f"/api/assignments/{assignment.id}/final-evaluation.pdf")

    pdf = client.get(_pdf_url(assignment))
    assert pdf.status_code == status.HTTP_200_OK
    assert pdf["Content-Type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF-1.4")
    assert b"Classifica" in pdf.content


@pytest.mark.django_db
@pytest.mark.parametrize(
    "evaluation_status",
    [
        InternshipFinalEvaluation.STATUS_DRAFT,
        InternshipFinalEvaluation.STATUS_SUBMITTED_BY_COMPANY,
        InternshipFinalEvaluation.STATUS_REVIEWED_BY_DIRECTOR,
    ],
)
def test_student_cannot_read_or_download_non_finalized_final_evaluation(evaluation_status):
    _school_year, _course, director, assignment = _mk_completed_assignment(f"student_eval_{evaluation_status[:4]}")
    _create_evaluation(assignment, director, status_value=evaluation_status)

    client = APIClient()
    client.force_authenticate(assignment.enrollment.student_profile.user)

    assert client.get(_detail_url(assignment)).status_code == status.HTTP_404_NOT_FOUND
    assert client.get(_pdf_url(assignment)).status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_student_cannot_access_another_students_final_evaluation():
    school_year = _active_year()
    course = Course.objects.create(name="Multimedia", code="MMFE")
    director = User.objects.create_user(username="dir_eval_other", email="dir_eval_other@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="student_eval_5", course=course, school_year=school_year, director=director)
    other_assignment = _mk_assignment_scope(slug="student_eval_6", course=course, school_year=school_year, director=director)
    _mark_assignment_completed(assignment)
    _mark_assignment_completed(other_assignment)
    _create_evaluation(assignment, director)

    client = APIClient()
    client.force_authenticate(other_assignment.enrollment.student_profile.user)

    assert client.get(_detail_url(assignment)).status_code == status.HTTP_404_NOT_FOUND
    assert client.get(_pdf_url(assignment)).status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_company_cannot_access_student_final_evaluation_endpoint():
    _school_year, _course, director, assignment = _mk_completed_assignment("student_eval_7")
    _create_evaluation(assignment, director)

    client = APIClient()
    client.force_authenticate(assignment.internship.company.user)

    assert client.get(_detail_url(assignment)).status_code == status.HTTP_404_NOT_FOUND
    assert client.get(_pdf_url(assignment)).status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_director_cannot_access_final_evaluation_outside_curricular_year_scope_by_id():
    school_year = _active_year("CY")
    course = Course.objects.create(name="Informática", code="IFECY")
    director = User.objects.create_user(
        username="dir_eval_cy",
        email="dir_eval_cy@escola.example",
        role="director",
        password="pass",
    )
    _link_user_to_course(director, school_year, course, curricular_years=[2])
    assignment = _mk_assignment_scope(
        slug="student_eval_cy",
        course=course,
        school_year=school_year,
        director=director,
        curricular_year=3,
    )
    _mark_assignment_completed(assignment)
    _create_evaluation(assignment, director)

    client = APIClient()
    client.force_authenticate(director)

    assert client.get(_detail_url(assignment)).status_code == status.HTTP_404_NOT_FOUND
    assert client.get(_pdf_url(assignment)).status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_final_package_includes_final_evaluation_only_when_finalized():
    school_year, course, director, assignment = _mk_completed_assignment("student_eval_8")
    _create_evaluation(assignment, director)
    client = APIClient()
    client.force_authenticate(assignment.enrollment.student_profile.user)

    finalized_response = client.get(f"/api/assignments/{assignment.id}/final-package/")
    assert finalized_response.status_code == status.HTTP_200_OK
    with zipfile.ZipFile(BytesIO(finalized_response.content)) as archive:
        names = set(archive.namelist())
        assert "estagio/avaliacao_final.pdf" in names

    other_assignment = _mk_assignment_scope(slug="student_eval_9", course=course, school_year=school_year, director=director)
    _mark_assignment_completed(other_assignment)
    _create_evaluation(
        other_assignment,
        director,
        status_value=InternshipFinalEvaluation.STATUS_SUBMITTED_BY_COMPANY,
    )
    other_client = APIClient()
    other_client.force_authenticate(other_assignment.enrollment.student_profile.user)
    non_finalized_response = other_client.get(f"/api/assignments/{other_assignment.id}/final-package/")
    assert non_finalized_response.status_code == status.HTTP_200_OK
    with zipfile.ZipFile(BytesIO(non_finalized_response.content)) as archive:
        names = set(archive.namelist())
        assert "estagio/avaliacao_final.pdf" not in names
