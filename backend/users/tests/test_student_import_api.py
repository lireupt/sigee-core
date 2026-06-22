from datetime import date, timedelta
from unittest.mock import patch

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient, APIRequestFactory, force_authenticate

from users.models import (
    ClassGroup,
    Course,
    CurricularYear,
    DomainEvent,
    Invite,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    StudentProfile,
    User,
)
from users.invite_views import StudentImportTemplateView, _batched_values, _build_student_import_template_xlsx


@pytest.fixture(autouse=True)
def escola_school_domain(monkeypatch):
    """Pin school-domain config to escola.example for this module."""
    monkeypatch.setenv("SIGEE_SCHOOL_EMAIL_DOMAIN", "escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_TEMPLATE", "a{process_number}@escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_REGEX", r"^a(?P<process_number>\d+)@escola.example$")
    monkeypatch.setenv("SIGEE_DIRECTOR_EMAIL_REGEX", r"^[a-z]+(?:\.[a-z]+)+@escola.example$")
    monkeypatch.setenv("SIGEE_TECHNICIAN_EMAIL_REGEX", r"^[a-z]+(?:-[a-z]+)+@escola.example$")
    monkeypatch.delenv("AUTH_ALLOWED_EMAIL_DOMAINS", raising=False)


def _mk_class_group(course, school_year, *, curricular_year=3, code=None, is_active=True):
    # Default the code to ``T{curricular_year}`` so multiple turmas in the
    # same school year (distinct curricular_years) don't collide on the
    # ``(school_year, turma)`` unique constraint.
    if code is None:
        code = f"T{curricular_year}"
    from tests.helpers.director_scope import ensure_class_group
    cg = ensure_class_group(
        course,
        school_year=school_year,
        curricular_year=curricular_year,
        code=code,
    )
    if cg.is_active != is_active:
        cg.is_active = is_active
        cg.save(update_fields=["is_active"])
    return cg


def _mk_school_year(code="2025/2026", status_value=SchoolYear.STATUS_ACTIVE):
    return SchoolYear.objects.create(
        code=code,
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=status_value,
    )


def _mk_scoped_super_director(course, school_year):
    user = User.objects.create_user(
        username=f"sup_{course.code.lower()}",
        email=f"sup_{course.code.lower()}@escola.example",
        password="pass",
        role="super_director",
    )
    group = OperationalGroup.objects.create(name=f"Grupo {course.code}", is_active=True)
    OperationalGroupMembership.objects.create(
        group=group,
        user=user,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    OperationalGroupCourse.objects.create(group=group, course=course)
    return user


def _mk_scoped_director(course, school_year):
    from tests.helpers.director_scope import assign_director_to_course

    user = User.objects.create_user(
        username=f"dir_{course.code.lower()}",
        email=f"dir_{course.code.lower()}@escola.example",
        password="pass",
        role="director",
    )
    # Match ``_mk_class_group`` default (``T{curricular_year}``) so the
    # director's per-class scope covers the same turma the tests build.
    assign_director_to_course(
        user,
        course,
        school_year=school_year,
        curricular_year=3,
        class_group_code="T3",
        group_name=f"Grupo Diretor {course.code}",
    )
    return user


def _mk_scoped_director_for_curricular_years(course, school_year, values):
    from tests.helpers.director_scope import assign_director_to_course

    user = User.objects.create_user(
        username=f"dir_cy_{course.code.lower()}",
        email=f"dir_cy_{course.code.lower()}@escola.example",
        password="pass",
        role="director",
    )
    # The tests pass ``_mk_class_group(course, school_year, curricular_year=N)``
    # which always materialises a turma with ``code="T"``. Match that so the
    # director's per-class scope covers it.
    for value in values:
        assign_director_to_course(
            user,
            course,
            school_year=school_year,
            curricular_year=value,
            class_group_code=f"T{value}",
            group_name=f"Grupo Diretor CY {course.code}",
        )
    return user


def _csv_file(content: str, name="students.csv"):
    return SimpleUploadedFile(name, content.encode("utf-8"), content_type="text/csv")


def _xlsx_file(name="students.xlsx"):
    return SimpleUploadedFile(
        name,
        _build_student_import_template_xlsx(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


def _valid_csv():
    return "process_number,nif\n15379,291957064\n"


@pytest.mark.django_db
def test_student_import_preview_uses_active_year_and_returns_row_classification():
    school_year = _mk_school_year()
    course = Course.objects.create(name="TGPSI", code="GPSI")
    super_director = _mk_scoped_super_director(course, school_year)
    User.objects.create_user(username="existing_student", email="a16046@escola.example", password="pass", role="student")
    Invite.objects.create(
        email="a13114@escola.example",
        role="student",
        target_role="student",
        status=Invite.STATUS_PENDING,
        token_hash=Invite.hash_token("tok-import-preview"),
        expires_at=timezone.now() + timedelta(days=7),
        scope_course=course,
        scope_school_year=school_year.code,
        meta={"course_id": str(course.id), "school_year": school_year.code},
    )

    cg = _mk_class_group(course, school_year)
    client = APIClient()
    client.force_authenticate(super_director)
    file = _csv_file(
        "process_number,nif\n"
        "15379,291957064\n"
        "16046,254823416\n"
        "13114,274789566\n"
        "15A00,274789566\n"
    )

    resp = client.post("/api/student-imports/preview/", {"course_id": course.id, "curricular_year": 3, "class_group_id": cg.id, "file": file}, format="multipart")

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["school_year"] == school_year.code
    assert resp.data["valid_count"] == 1
    assert resp.data["duplicate_count"] == 2
    assert resp.data["invalid_count"] == 1
    assert resp.data["valid_rows"][0]["email"] == "a15379@escola.example"
    duplicate_statuses = {row["status"] for row in resp.data["duplicate_rows"]}
    assert duplicate_statuses == {"already_exists", "conflicting_invite"}
    assert DomainEvent.objects.filter(event_type="student_import_previewed").exists()


@pytest.mark.django_db
def test_student_import_preview_rejects_unsupported_curricular_year():
    school_year = _mk_school_year()
    course = Course.objects.create(name="TGPSI", code="GPSI-UNSUPPORTED")
    super_director = _mk_scoped_super_director(course, school_year)
    CurricularYear.objects.update_or_create(value=4, defaults={"label": "4.º ano", "ordering": 4, "is_active": True})

    client = APIClient()
    client.force_authenticate(super_director)
    resp = client.post(
        "/api/student-imports/preview/",
        {"course_id": course.id, "curricular_year": 4, "file": _csv_file(_valid_csv())},
        format="multipart",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "curricular_year" in str(resp.data)


@pytest.mark.django_db
def test_student_import_preview_marks_duplicate_process_numbers_inside_file():
    school_year = _mk_school_year()
    course = Course.objects.create(name="TGPSI", code="GPSI")
    super_director = _mk_scoped_super_director(course, school_year)
    cg = _mk_class_group(course, school_year)
    client = APIClient()
    client.force_authenticate(super_director)
    file = _csv_file(
        "process_number,nif\n"
        "15379,291957064\n"
        "15379,254823416\n"
    )

    resp = client.post("/api/student-imports/preview/", {"course_id": course.id, "curricular_year": 3, "class_group_id": cg.id, "file": file}, format="multipart")

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["valid_count"] == 0
    assert resp.data["duplicate_count"] == 2
    assert {row["status"] for row in resp.data["duplicate_rows"]} == {"duplicate_in_file"}


@pytest.mark.django_db
def test_student_import_preview_marks_existing_student_process_number():
    school_year = _mk_school_year()
    course = Course.objects.create(name="TGPSI", code="GPSI")
    super_director = _mk_scoped_super_director(course, school_year)
    existing_user = User.objects.create_user(
        username="existing_profile",
        email="other@escola.example",
        password="pass",
        role="student",
    )
    StudentProfile.objects.create(user=existing_user, student_number="15379")
    cg = _mk_class_group(course, school_year)
    client = APIClient()
    client.force_authenticate(super_director)
    file = _csv_file("process_number,nif\n15379,291957064\n")

    resp = client.post("/api/student-imports/preview/", {"course_id": course.id, "curricular_year": 3, "class_group_id": cg.id, "file": file}, format="multipart")

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["valid_count"] == 0
    assert resp.data["duplicate_count"] == 1
    assert resp.data["duplicate_rows"][0]["status"] == "already_exists"
    assert resp.data["duplicate_rows"][0]["errors"] == ["O número de processo já existe no sistema."]


@pytest.mark.django_db
def test_student_import_preview_accepts_xlsx():
    school_year = _mk_school_year()
    course = Course.objects.create(name="TGPSI", code="GPSI")
    super_director = _mk_scoped_super_director(course, school_year)
    cg = _mk_class_group(course, school_year)
    client = APIClient()
    client.force_authenticate(super_director)

    resp = client.post("/api/student-imports/preview/", {"course_id": course.id, "curricular_year": 3, "class_group_id": cg.id, "file": _xlsx_file()}, format="multipart")

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["valid_count"] == 3
    assert resp.data["duplicate_count"] == 0
    assert resp.data["invalid_count"] == 0


@pytest.mark.django_db
def test_student_import_preview_allows_any_course_for_super_director():
    # Updated contract: ``super_director`` has global access. The import
    # preview must accept any course, regardless of supervisor memberships.
    school_year = _mk_school_year()
    course = Course.objects.create(name="TGPSI", code="GPSI")
    other_course = Course.objects.create(name="TMEC", code="MEC")
    super_director = _mk_scoped_super_director(course, school_year)
    other_cg = _mk_class_group(other_course, school_year)
    client = APIClient()
    client.force_authenticate(super_director)
    file = _csv_file("process_number,nif\n15379,291957064\n")

    resp = client.post("/api/student-imports/preview/", {"course_id": other_course.id, "curricular_year": 3, "class_group_id": other_cg.id, "file": file}, format="multipart")

    assert resp.status_code == status.HTTP_200_OK
    # The course is no longer rejected as "out of scope".
    assert resp.data["valid_count"] + resp.data["invalid_count"] == 1
    if resp.data["invalid_rows"]:
        assert resp.data["invalid_rows"][0]["status"] != "out_of_scope"


@pytest.mark.django_db
def test_student_import_preview_csv_reports_missing_header_clearly():
    school_year = _mk_school_year()
    course = Course.objects.create(name="TGPSI", code="GPSI")
    super_director = _mk_scoped_super_director(course, school_year)
    cg = _mk_class_group(course, school_year)
    client = APIClient()
    client.force_authenticate(super_director)
    file = _csv_file("process_number\n15379\n")

    resp = client.post("/api/student-imports/preview/", {"course_id": course.id, "curricular_year": 3, "class_group_id": cg.id, "file": file}, format="multipart")

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert resp.data["detail"] == "Falta a coluna obrigatória: nif"


@pytest.mark.django_db
def test_student_import_preview_xlsx_reports_missing_header_clearly():
    school_year = _mk_school_year()
    course = Course.objects.create(name="TGPSI", code="GPSI")
    super_director = _mk_scoped_super_director(course, school_year)
    cg = _mk_class_group(course, school_year)
    client = APIClient()
    client.force_authenticate(super_director)
    bad_xlsx = SimpleUploadedFile(
        "bad.xlsx",
        _build_student_import_template_xlsx(
            headers=["process_number", "foo"],
        ),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )

    resp = client.post("/api/student-imports/preview/", {"course_id": course.id, "curricular_year": 3, "class_group_id": cg.id, "file": bad_xlsx}, format="multipart")

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "Falta a coluna obrigatória" in resp.data["detail"] or "Nome de coluna inválido" in resp.data["detail"]


@pytest.mark.django_db
def test_student_import_preview_reports_year_header_hint():
    school_year = _mk_school_year()
    course = Course.objects.create(name="TGPSI", code="GPSI")
    super_director = _mk_scoped_super_director(course, school_year)
    cg = _mk_class_group(course, school_year)
    client = APIClient()
    client.force_authenticate(super_director)
    file = _csv_file("process_number,nif,year\n15379,291957064,3\n")

    resp = client.post("/api/student-imports/preview/", {"course_id": course.id, "curricular_year": 3, "class_group_id": cg.id, "file": file}, format="multipart")

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert resp.data["detail"] == "Nome de coluna inválido: year. Use a seleção Ano de escolaridade na plataforma."


@pytest.mark.django_db
def test_student_import_batched_values_supports_chunked_queries(monkeypatch):
    User.objects.create_user(username="chunk-1", email="a10001@escola.example", password="pass", role="student")
    User.objects.create_user(username="chunk-3", email="a10003@escola.example", password="pass", role="student")
    observed_chunks = []

    from users import invite_views

    original_iter_chunks = invite_views._iter_chunks

    def tracked_iter_chunks(values, chunk_size=1000):
        for chunk in original_iter_chunks(values, chunk_size=2):
            observed_chunks.append(list(chunk))
            yield chunk

    monkeypatch.setattr(invite_views, "_iter_chunks", tracked_iter_chunks)

    result = _batched_values(
        User,
        "email",
        ["a10001@escola.example", "a10002@escola.example", "a10003@escola.example"],
    )

    assert result == {"a10001@escola.example", "a10003@escola.example"}
    assert len(observed_chunks) == 2


@pytest.mark.django_db
@patch("users.invite_views.send_student_invite_email")
def test_student_import_confirm_creates_invites_and_audit_events(_send_email):
    school_year = _mk_school_year()
    course = Course.objects.create(name="TGPSI", code="GPSI")
    super_director = _mk_scoped_super_director(course, school_year)
    cg = _mk_class_group(course, school_year)
    client = APIClient()
    client.force_authenticate(super_director)

    payload = {
        "preview_id": "preview-1",
        "course_id": course.id,
        "curricular_year": 3,
        "class_group_id": cg.id,
        "rows": [
            {
                "row_number": 2,
                "process_number": "15379",
                "nif": "291957064",
                "class_group": "T",
                "curricular_year": 3,
                "email": "a15379@escola.example",
            }
        ],
    }
    resp = client.post("/api/student-imports/confirm/", payload, format="json")

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["created"] == 1
    invite = Invite.objects.get(email="a15379@escola.example")
    assert invite.meta["nif"] == "291957064"
    assert invite.meta["curricular_year"] == 3
    assert invite.scope_course_id == course.id
    assert invite.scope_school_year == school_year.code
    assert DomainEvent.objects.filter(event_type="student_import_confirmed").exists()
    assert DomainEvent.objects.filter(event_type="student_import_invites_created").exists()


@pytest.mark.django_db
@patch("users.invite_views.send_student_invite_email")
def test_student_import_confirm_revalidates_duplicates(_send_email):
    school_year = _mk_school_year()
    course = Course.objects.create(name="TGPSI", code="GPSI")
    super_director = _mk_scoped_super_director(course, school_year)
    Invite.objects.create(
        email="a15379@escola.example",
        role="student",
        target_role="student",
        status=Invite.STATUS_PENDING,
        token_hash=Invite.hash_token("tok-import-confirm-dup"),
        expires_at=timezone.now() + timedelta(days=7),
        scope_course=course,
        scope_school_year=school_year.code,
        meta={"course_id": str(course.id), "school_year": school_year.code},
    )
    cg = _mk_class_group(course, school_year)
    client = APIClient()
    client.force_authenticate(super_director)

    payload = {
        "preview_id": "preview-2",
        "course_id": course.id,
        "curricular_year": 3,
        "class_group_id": cg.id,
        "rows": [
            {
                "row_number": 2,
                "process_number": "15379",
                "nif": "291957064",
                "class_group": "T",
                "curricular_year": 3,
                "email": "a15379@escola.example",
            }
        ],
    }
    resp = client.post("/api/student-imports/confirm/", payload, format="json")

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["created"] == 0
    assert len(resp.data["duplicates"]) == 1


@pytest.mark.django_db
def test_student_import_confirm_accepts_rows_for_any_course_for_super_director():
    # Updated contract: ``super_director`` has global access. The confirm
    # step accepts rows for any course; "out_of_scope" only applies to DCs.
    school_year = _mk_school_year()
    course = Course.objects.create(name="TGPSI", code="GPSI")
    other_course = Course.objects.create(name="TMEC", code="MEC")
    super_director = _mk_scoped_super_director(course, school_year)
    other_cg = _mk_class_group(other_course, school_year)
    client = APIClient()
    client.force_authenticate(super_director)

    payload = {
        "preview_id": "preview-out-of-scope",
        "course_id": other_course.id,
        "curricular_year": 3,
        "class_group_id": other_cg.id,
        "rows": [
            {
                "row_number": 2,
                "process_number": "15379",
                "nif": "291957064",
                "class_group": "T",
                "curricular_year": 3,
                "email": "a15379@escola.example",
            }
        ],
    }
    resp = client.post("/api/student-imports/confirm/", payload, format="json")

    assert resp.status_code == status.HTTP_200_OK
    # No row is rejected as "out_of_scope" for a SuperDC.
    invalid_statuses = {item.get("status") for item in resp.data.get("invalid", [])}
    assert "out_of_scope" not in invalid_statuses


@pytest.mark.django_db
def test_student_import_template_download_csv():
    school_year = _mk_school_year()
    course = Course.objects.create(name="TGPSI", code="GPSI")
    super_director = _mk_scoped_super_director(course, school_year)
    factory = APIRequestFactory()
    request = factory.get("/api/student-imports/template/", {"file_format": "csv"})
    force_authenticate(request, user=super_director)
    resp = StudentImportTemplateView.as_view()(request)

    assert resp.status_code == status.HTTP_200_OK
    assert "process_number,nif" in resp.content.decode("utf-8")
    assert "class_group" not in resp.content.decode("utf-8")
    assert "curricular_year" not in resp.content.decode("utf-8")


@pytest.mark.django_db
def test_student_import_template_download_xlsx():
    school_year = _mk_school_year()
    course = Course.objects.create(name="TGPSI", code="GPSI")
    super_director = _mk_scoped_super_director(course, school_year)
    factory = APIRequestFactory()
    request = factory.get("/api/student-imports/template/", {"file_format": "xlsx"})
    force_authenticate(request, user=super_director)
    resp = StudentImportTemplateView.as_view()(request)

    assert resp.status_code == status.HTTP_200_OK
    assert resp["Content-Type"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@pytest.mark.django_db
def test_director_student_import_preview_uses_same_scoped_flow():
    school_year = _mk_school_year()
    course = Course.objects.create(name="TGPSI", code="GPSI")
    director = _mk_scoped_director(course, school_year)
    cg = _mk_class_group(course, school_year)
    client = APIClient()
    client.force_authenticate(director)
    file = _csv_file("process_number,nif\n15379,291957064\n")

    resp = client.post("/api/student-imports/preview/", {"course_id": course.id, "curricular_year": 3, "class_group_id": cg.id, "file": file}, format="multipart")

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["valid_count"] == 1
    assert resp.data["course_id"] == course.id


@pytest.mark.django_db
def test_director_student_import_preview_succeeds_when_selected_curricular_year_is_allowed():
    school_year = _mk_school_year()
    course = Course.objects.create(name="TGPSI", code="GPSI")
    director = _mk_scoped_director_for_curricular_years(course, school_year, [2])
    cg = _mk_class_group(course, school_year, curricular_year=2)
    client = APIClient()
    client.force_authenticate(director)
    file = _csv_file(_valid_csv())

    resp = client.post(
        "/api/student-imports/preview/",
        {"course_id": course.id, "curricular_year": 2, "class_group_id": cg.id, "file": file},
        format="multipart",
    )

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["valid_count"] == 1
    assert resp.data["valid_rows"][0]["curricular_year"] == 2


@pytest.mark.django_db
def test_director_student_import_preview_fails_when_selected_curricular_year_is_not_allowed():
    school_year = _mk_school_year()
    course = Course.objects.create(name="TGPSI", code="GPSI")
    director = _mk_scoped_director_for_curricular_years(course, school_year, [2])
    cg = _mk_class_group(course, school_year, curricular_year=3)
    client = APIClient()
    client.force_authenticate(director)
    file = _csv_file(_valid_csv())

    resp = client.post(
        "/api/student-imports/preview/",
        {"course_id": course.id, "curricular_year": 3, "class_group_id": cg.id, "file": file},
        format="multipart",
    )

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["valid_count"] == 0
    assert resp.data["invalid_rows"][0]["errors"] == [
        "Não tem permissão para importar alunos para este ano de escolaridade."
    ]


@pytest.mark.django_db
def test_student_import_preview_rejects_csv_curricular_year_header():
    school_year = _mk_school_year()
    course = Course.objects.create(name="TGPSI", code="GPSI")
    director = _mk_scoped_director(course, school_year)
    cg = _mk_class_group(course, school_year)
    client = APIClient()
    client.force_authenticate(director)
    file = _csv_file("process_number,nif,curricular_year\n15379,291957064,3\n")

    resp = client.post(
        "/api/student-imports/preview/",
        {"course_id": course.id, "curricular_year": 3, "class_group_id": cg.id, "file": file},
        format="multipart",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert resp.data["detail"] == "O ficheiro não deve definir o ano de escolaridade; selecione-o na plataforma."


@pytest.mark.django_db
@patch("users.invite_views.send_student_invite_email")
def test_director_student_import_confirm_creates_invites_in_scope(_send_email):
    school_year = _mk_school_year()
    course = Course.objects.create(name="TGPSI", code="GPSI")
    director = _mk_scoped_director(course, school_year)
    cg = _mk_class_group(course, school_year)
    client = APIClient()
    client.force_authenticate(director)

    payload = {
        "preview_id": "preview-dir-1",
        "course_id": course.id,
        "curricular_year": 3,
        "class_group_id": cg.id,
        "rows": [
            {
                "row_number": 2,
                "process_number": "15379",
                "nif": "291957064",
                "class_group": "T",
                "curricular_year": 3,
                "email": "a15379@escola.example",
            }
        ],
    }
    resp = client.post("/api/student-imports/confirm/", payload, format="json")

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["created"] == 1
    invite = Invite.objects.get(email="a15379@escola.example")
    assert invite.scope_course_id == course.id
    assert invite.scope_school_year == school_year.code


@pytest.mark.django_db
@patch("users.invite_views.send_student_invite_email")
def test_director_student_import_confirm_rejects_curricular_year_outside_scope(_send_email):
    school_year = _mk_school_year()
    course = Course.objects.create(name="TGPSI", code="GPSI")
    director = _mk_scoped_director_for_curricular_years(course, school_year, [2])
    cg = _mk_class_group(course, school_year, curricular_year=3)
    client = APIClient()
    client.force_authenticate(director)

    payload = {
        "preview_id": "preview-dir-outside-year",
        "course_id": course.id,
        "curricular_year": 3,
        "class_group_id": cg.id,
        "rows": [
            {
                "row_number": 2,
                "process_number": "15379",
                "nif": "291957064",
                "class_group": "T",
                "email": "a15379@escola.example",
            }
        ],
    }
    resp = client.post("/api/student-imports/confirm/", payload, format="json")

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["created"] == 0
    assert resp.data["invalid"][0]["errors"] == [
        "Não tem permissão para importar alunos para este ano de escolaridade."
    ]


@pytest.mark.django_db
def test_director_student_import_template_download_csv():
    school_year = _mk_school_year()
    course = Course.objects.create(name="TGPSI", code="GPSI")
    director = _mk_scoped_director(course, school_year)
    factory = APIRequestFactory()
    request = factory.get("/api/student-imports/template/", {"file_format": "csv"})
    force_authenticate(request, user=director)
    resp = StudentImportTemplateView.as_view()(request)

    assert resp.status_code == status.HTTP_200_OK
    assert "process_number,nif" in resp.content.decode("utf-8")
    assert "class_group" not in resp.content.decode("utf-8")
    assert "curricular_year" not in resp.content.decode("utf-8")
