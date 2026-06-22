import json
import zipfile
from datetime import date
from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import AssignmentDocument, InternshipAssignment, InternshipDailySummaryReport
from internships.tests.test_final_daily_log_map_api import (
    _link_user_to_course,
    _mark_assignment_completed,
    _mk_assignment_scope,
)
from users.models import Course, SchoolYear, User


def _package_url(assignment):
    return f"/api/assignments/{assignment.id}/final-package/"


def _mk_file(name="documento.pdf", body=b"%PDF-1.4\n% valid pdf"):
    return SimpleUploadedFile(name, body, content_type="application/pdf")


def _active_year():
    return SchoolYear.objects.create(
        code="2051/2052",
        starts_on=date(2051, 9, 1),
        ends_on=date(2052, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )


@pytest.mark.django_db
def test_student_can_download_final_package_zip_with_manifest_and_validated_files():
    school_year = _active_year()
    course = Course.objects.create(name="Informatica", code="INFZIP")
    director = User.objects.create_user(username="dir_zip_1", email="dir_zip_1@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="zip1", course=course, school_year=school_year, director=director)
    _mark_assignment_completed(assignment)

    report = InternshipDailySummaryReport.objects.create(
        assignment=assignment,
        status=InternshipDailySummaryReport.STATUS_APPROVED,
        generated_pdf_at=timezone.now(),
    )
    report.generated_pdf.save("relatorio_final.pdf", _mk_file("relatorio_final.pdf"), save=True)

    AssignmentDocument.objects.create(
        assignment=assignment,
        name="Documento validado",
        file=_mk_file("validado.pdf"),
        status=AssignmentDocument.Status.VALIDATED,
        reviewed_by=director,
        reviewed_at=timezone.now(),
    )
    AssignmentDocument.objects.create(
        assignment=assignment,
        name="Documento rejeitado",
        file=_mk_file("rejeitado.pdf"),
        status=AssignmentDocument.Status.REJECTED,
        reviewed_by=director,
        reviewed_at=timezone.now(),
        review_comment="Rejeitado.",
    )

    student = assignment.enrollment.student_profile.user
    client = APIClient()
    client.force_authenticate(student)

    response = client.get(_package_url(assignment))

    assert response.status_code == status.HTTP_200_OK
    assert response["Content-Type"] == "application/zip"
    assert "pacote_final_estagio" in response["Content-Disposition"]

    with zipfile.ZipFile(BytesIO(response.content)) as archive:
        names = set(archive.namelist())
        assert "estagio/mapa_final.pdf" in names
        assert "estagio/relatorio_final.pdf" in names
        assert any(name.startswith("estagio/documentos/validado") and name.endswith(".pdf") for name in names)
        assert not any(name.startswith("estagio/documentos/rejeitado") for name in names)
        assert "estagio/manifest.json" in names

        manifest = json.loads(archive.read("estagio/manifest.json").decode("utf-8"))
        included_paths = {item["path"] for item in manifest["included_files"]}
        assignment_document_paths = {
            item["path"]
            for item in manifest["included_files"]
            if item["type"] == "assignment_document"
        }
        assert manifest["student_name"]
        assert manifest["company"]
        assert manifest["course"] == course.name
        assert "estagio/mapa_final.pdf" in included_paths
        assert "estagio/relatorio_final.pdf" in included_paths
        assert len(assignment_document_paths) == 1
        assert next(iter(assignment_document_paths)).startswith("estagio/documentos/validado")


@pytest.mark.django_db
def test_final_package_blocks_active_assignment():
    school_year = _active_year()
    course = Course.objects.create(name="Gestao", code="GSTZIP")
    director = User.objects.create_user(username="dir_zip_2", email="dir_zip_2@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="zip2", course=course, school_year=school_year, director=director)

    client = APIClient()
    client.force_authenticate(assignment.enrollment.student_profile.user)
    response = client.get(_package_url(assignment))

    assert response.status_code == status.HTTP_409_CONFLICT


@pytest.mark.django_db
def test_final_package_blocks_student_from_other_assignment():
    school_year = _active_year()
    course = Course.objects.create(name="Multimedia", code="MMZIP")
    director = User.objects.create_user(username="dir_zip_3", email="dir_zip_3@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="zip3", course=course, school_year=school_year, director=director)
    other_assignment = _mk_assignment_scope(slug="zip4", course=course, school_year=school_year, director=director)
    _mark_assignment_completed(assignment)

    client = APIClient()
    client.force_authenticate(other_assignment.enrollment.student_profile.user)
    response = client.get(_package_url(assignment))

    assert response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_director_in_scope_can_download_final_package_but_company_cannot():
    school_year = _active_year()
    course = Course.objects.create(name="Design", code="DSGZIP")
    director = User.objects.create_user(username="dir_zip_4", email="dir_zip_4@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="zip5", course=course, school_year=school_year, director=director)
    _mark_assignment_completed(assignment)

    director_client = APIClient()
    director_client.force_authenticate(director)
    company_client = APIClient()
    company_client.force_authenticate(assignment.internship.company.user)

    assert director_client.get(_package_url(assignment)).status_code == status.HTTP_200_OK
    assert company_client.get(_package_url(assignment)).status_code == status.HTTP_404_NOT_FOUND
