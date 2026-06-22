from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import AssignmentDocument, DocumentTemplate, Internship, InternshipAssignment
from internships.utils.schedule import replace_internship_schedule_days
from tests.helpers.director_scope import (
    assign_director_to_course,
    assign_super_director_to_course,
    ensure_class_group,
)
from users.models import (
    CompanyProfile,
    Course,
    CurricularYear,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)


def _mk_file(name="document.pdf"):
    return SimpleUploadedFile(name, b"%PDF-1.4\n% valid pdf", content_type="application/pdf")


def _link_user_to_course(user, school_year, course, *, supervisor=False, curricular_years=None):
    if supervisor:
        return assign_super_director_to_course(
            user,
            course,
            group_name=f"Grupo {user.username} {course.code}",
        )
    years = list(curricular_years or [3])
    last = None
    for value in years:
        last = assign_director_to_course(
            user,
            course,
            school_year=school_year,
            curricular_year=value,
            class_group_code=f"{value}A-{course.code}",
            group_name=f"Grupo {user.username} {course.code}",
        )
    return last.group_course.group if last else None


def _mk_company(*, slug: str) -> CompanyProfile:
    user = User.objects.create_user(
        username=f"company_{slug}",
        email=f"company_{slug}@example.com",
        role="company",
        password="pass",
    )
    return CompanyProfile.objects.create(
        user=user,
        nif=f"{900000000 + User.objects.count():09d}",
        legal_name=f"Empresa {slug}",
        company_email=user.email,
        contact_name="Contact",
        contact_email="contact@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )


def _mk_assignment_scope(
    *,
    slug: str,
    course: Course,
    school_year: SchoolYear,
    director: User,
    curricular_year: int = 3,
) -> InternshipAssignment:
    student = User.objects.create_user(
        username=f"student_{slug}",
        email=f"student_{slug}@escola.example",
        role="student",
        password="pass",
    )
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    cg_code = f"{curricular_year}A-{course.code}"
    cg = ensure_class_group(course, school_year=school_year, curricular_year=curricular_year, code=cg_code)
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        class_group=cg_code,
        class_group_ref=cg,
        curricular_year=curricular_year,
        required_total_minutes=600,
    )
    company = _mk_company(slug=slug)
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title=f"Estágio {slug}",
        description="Desc",
        location="Cidade Exemplo",
        slots=1,
        status=Internship.STATUS_ACTIVE,
        start_date=school_year.starts_on + timedelta(days=10),
        end_date=school_year.starts_on + timedelta(days=20),
        final_start_date=school_year.starts_on + timedelta(days=10),
        final_end_date=school_year.starts_on + timedelta(days=20),
        final_weekdays=["mon", "tue", "wed", "thu", "fri"],
        final_time_start="09:00",
        final_time_end="16:00",
        final_break_minutes=60,
        final_total_minutes=360,
        required_total_minutes=600,
    )
    replace_internship_schedule_days(
        internship,
        "final",
        [
            {"weekday": "mon", "expected_hours": Decimal("6.0"), "is_active": True},
            {"weekday": "tue", "expected_hours": Decimal("6.0"), "is_active": True},
            {"weekday": "wed", "expected_hours": Decimal("6.0"), "is_active": True},
            {"weekday": "thu", "expected_hours": Decimal("6.0"), "is_active": True},
            {"weekday": "fri", "expected_hours": Decimal("6.0"), "is_active": True},
        ],
    )
    return InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )


@pytest.mark.django_db
def test_director_can_list_documents_for_in_scope_assignment():
    school_year = SchoolYear.objects.create(
        code="2033/2034",
        starts_on=date(2033, 9, 1),
        ends_on=date(2034, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="TGPSI", code="GPSI")
    director = User.objects.create_user(username="dir_docs_1", email="dir_docs_1@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="docs1", course=course, school_year=school_year, director=director)
    template = DocumentTemplate.objects.create(
        code="plano-estagio",
        name="Plano de estágio",
        file=_mk_file("template.pdf"),
        course=course,
        school_year=school_year,
        created_by=director,
    )
    older_document = AssignmentDocument.objects.create(
        assignment=assignment,
        name="Documento antigo",
        file=_mk_file("antigo.pdf"),
        uploaded_by=director,
        template=template,
    )
    document = AssignmentDocument.objects.create(
        assignment=assignment,
        name="Plano",
        file=_mk_file("plano.pdf"),
        uploaded_by=director,
        template=template,
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.get(f"/api/assignments/{assignment.id}/documents/")

    assert resp.status_code == status.HTTP_200_OK
    assert len(resp.data) == 2
    assert resp.data[0]["id"] == document.id
    assert resp.data[0]["name"] == "Plano"
    assert resp.data[0]["template_code"] == "plano-estagio"
    assert resp.data[0]["template_name"] == "Plano de estágio"
    assert resp.data[1]["id"] == older_document.id


@pytest.mark.django_db
def test_director_cannot_list_documents_for_out_of_scope_assignment():
    school_year = SchoolYear.objects.create(
        code="2034/2035",
        starts_on=date(2034, 9, 1),
        ends_on=date(2035, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course_a = Course.objects.create(name="TGPSI", code="GPSI")
    course_b = Course.objects.create(name="Turismo", code="TUR")
    director_a = User.objects.create_user(username="dir_docs_a", email="dir_docs_a@escola.example", role="director", password="pass")
    director_b = User.objects.create_user(username="dir_docs_b", email="dir_docs_b@escola.example", role="director", password="pass")
    _link_user_to_course(director_a, school_year, course_a)
    _link_user_to_course(director_b, school_year, course_b)
    assignment_b = _mk_assignment_scope(slug="docs2", course=course_b, school_year=school_year, director=director_b)

    client = APIClient()
    client.force_authenticate(director_a)
    resp = client.get(f"/api/assignments/{assignment_b.id}/documents/")

    assert resp.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_director_cannot_access_assignment_documents_outside_curricular_year_scope_by_id():
    school_year = SchoolYear.objects.create(
        code="2034/2035-CY",
        starts_on=date(2034, 9, 1),
        ends_on=date(2035, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Informática", code="INFCY")
    director = User.objects.create_user(
        username="dir_docs_cy",
        email="dir_docs_cy@escola.example",
        role="director",
        password="pass",
    )
    _link_user_to_course(director, school_year, course, curricular_years=[2])
    assignment = _mk_assignment_scope(
        slug="docs_cy",
        course=course,
        school_year=school_year,
        director=director,
        curricular_year=3,
    )
    document = AssignmentDocument.objects.create(
        assignment=assignment,
        name="Relatório",
        file=_mk_file("report.pdf"),
        uploaded_by=director,
    )

    client = APIClient()
    client.force_authenticate(director)

    list_resp = client.get(f"/api/assignments/{assignment.id}/documents/")
    patch_resp = client.patch(
        f"/api/assignment-documents/{document.id}/",
        {"status": AssignmentDocument.Status.VALIDATED},
        format="json",
    )

    assert list_resp.status_code == status.HTTP_404_NOT_FOUND
    assert patch_resp.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_director_can_upload_document_with_optional_template():
    school_year = SchoolYear.objects.create(
        code="2035/2036",
        starts_on=date(2035, 9, 1),
        ends_on=date(2036, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Informática", code="INF")
    director = User.objects.create_user(username="dir_docs_upload", email="dir_docs_upload@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="docs3", course=course, school_year=school_year, director=director)
    template = DocumentTemplate.objects.create(
        code="internship-plan",
        name="Internship Plan",
        file=_mk_file("template.pdf"),
        course=course,
        school_year=school_year,
        created_by=director,
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.post(
        f"/api/assignments/{assignment.id}/documents/",
        {
            "name": "Plano assinado",
            "file": _mk_file("signed-plan.pdf"),
            "template": str(template.id),
        },
        format="multipart",
    )

    assert resp.status_code == status.HTTP_201_CREATED
    created = AssignmentDocument.objects.get(pk=resp.data["id"])
    assert created.assignment_id == assignment.id
    assert created.template_id == template.id
    assert created.uploaded_by_id == director.id
    assert created.status == AssignmentDocument.Status.UPLOADED


@pytest.mark.django_db
def test_assignment_document_upload_rejects_renamed_executable():
    school_year = SchoolYear.objects.create(
        code="2035/2036-SEC",
        starts_on=date(2035, 9, 1),
        ends_on=date(2036, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Informática Segurança", code="INFSEC")
    director = User.objects.create_user(username="dir_docs_sec", email="dir_docs_sec@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="docssec", course=course, school_year=school_year, director=director)

    client = APIClient()
    client.force_authenticate(director)
    resp = client.post(
        f"/api/assignments/{assignment.id}/documents/",
        {
            "name": "Documento inválido",
            "file": SimpleUploadedFile("renamed.pdf", b"MZ executable", content_type="application/pdf"),
        },
        format="multipart",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "file" in resp.data["error"]["fields"]


@pytest.mark.django_db
def test_template_scope_mismatch_is_rejected():
    school_year = SchoolYear.objects.create(
        code="2036/2037",
        starts_on=date(2036, 9, 1),
        ends_on=date(2037, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Informática", code="INF")
    other_course = Course.objects.create(name="Desporto", code="DSP")
    director = User.objects.create_user(username="dir_docs_mismatch", email="dir_docs_mismatch@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="docs4", course=course, school_year=school_year, director=director)
    bad_template = DocumentTemplate.objects.create(
        code="wrong",
        name="Wrong Template",
        file=_mk_file("wrong.pdf"),
        course=other_course,
        created_by=director,
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.post(
        f"/api/assignments/{assignment.id}/documents/",
        {
            "name": "Documento inválido",
            "file": _mk_file("invalid.pdf"),
            "template": str(bad_template.id),
        },
        format="multipart",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "template" in resp.data["error"]["fields"]


@pytest.mark.django_db
def test_director_can_validate_document_and_review_metadata_is_set_server_side():
    school_year = SchoolYear.objects.create(
        code="2037/2038",
        starts_on=date(2037, 9, 1),
        ends_on=date(2038, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Turismo", code="TUR")
    director = User.objects.create_user(username="dir_docs_review", email="dir_docs_review@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="docs5", course=course, school_year=school_year, director=director)
    document = AssignmentDocument.objects.create(
        assignment=assignment,
        name="Relatório",
        file=_mk_file("report.pdf"),
        uploaded_by=director,
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.patch(
        f"/api/assignment-documents/{document.id}/",
        {"status": AssignmentDocument.Status.VALIDATED},
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK
    document.refresh_from_db()
    assert document.status == AssignmentDocument.Status.VALIDATED
    assert document.reviewed_by_id == director.id
    assert document.reviewed_at is not None


@pytest.mark.django_db
def test_rejected_without_review_comment_fails():
    school_year = SchoolYear.objects.create(
        code="2038/2039",
        starts_on=date(2038, 9, 1),
        ends_on=date(2039, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="TGPSI", code="GPSI")
    director = User.objects.create_user(username="dir_docs_reject", email="dir_docs_reject@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="docs6", course=course, school_year=school_year, director=director)
    document = AssignmentDocument.objects.create(
        assignment=assignment,
        name="Declaração",
        file=_mk_file("statement.pdf"),
        uploaded_by=director,
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.patch(
        f"/api/assignment-documents/{document.id}/",
        {"status": AssignmentDocument.Status.REJECTED},
        format="json",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "review_comment" in resp.data["error"]["fields"]


@pytest.mark.django_db
def test_company_cannot_access_documents_and_student_can_only_read_validated_documents():
    school_year = SchoolYear.objects.create(
        code="2039/2040",
        starts_on=date(2039, 9, 1),
        ends_on=date(2040, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="TGPSI", code="GPSI")
    director = User.objects.create_user(username="dir_docs_forbidden", email="dir_docs_forbidden@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="docs7", course=course, school_year=school_year, director=director)
    document = AssignmentDocument.objects.create(
        assignment=assignment,
        name="Documento",
        file=_mk_file("document.pdf"),
        uploaded_by=director,
    )
    student = assignment.enrollment.student_profile.user
    company_user = assignment.internship.company.user

    student_client = APIClient()
    student_client.force_authenticate(student)
    company_client = APIClient()
    company_client.force_authenticate(company_user)

    student_list = student_client.get(f"/api/assignments/{assignment.id}/documents/")
    assert student_list.status_code == status.HTTP_200_OK
    assert student_list.data == []
    assert company_client.get(f"/api/assignments/{assignment.id}/documents/").status_code == status.HTTP_403_FORBIDDEN
    assert student_client.patch(
        f"/api/assignment-documents/{document.id}/",
        {"status": AssignmentDocument.Status.VALIDATED},
        format="json",
    ).status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_super_director_can_list_and_patch_but_cannot_create_assignment_documents():
    school_year = SchoolYear.objects.create(
        code="2040/2041",
        starts_on=date(2040, 9, 1),
        ends_on=date(2041, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Turismo", code="TUR")
    super_director = User.objects.create_user(
        username="sup_docs",
        email="sup_docs@escola.example",
        role="super_director",
        password="pass",
    )
    _link_user_to_course(super_director, school_year, course, supervisor=True)
    director = User.objects.create_user(username="dir_docs_owner", email="dir_docs_owner@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="docs8", course=course, school_year=school_year, director=director)
    document = AssignmentDocument.objects.create(
        assignment=assignment,
        name="Relatório final",
        file=_mk_file("final-report.pdf"),
        uploaded_by=director,
    )

    client = APIClient()
    client.force_authenticate(super_director)

    list_resp = client.get(f"/api/assignments/{assignment.id}/documents/")
    assert list_resp.status_code == status.HTTP_200_OK
    assert len(list_resp.data) == 1

    patch_resp = client.patch(
        f"/api/assignment-documents/{document.id}/",
        {"status": AssignmentDocument.Status.REJECTED, "review_comment": "Precisa de correção."},
        format="json",
    )
    assert patch_resp.status_code == status.HTTP_200_OK

    create_resp = client.post(
        f"/api/assignments/{assignment.id}/documents/",
        {"name": "Novo", "file": _mk_file("new.pdf")},
        format="multipart",
    )
    assert create_resp.status_code == status.HTTP_403_FORBIDDEN
