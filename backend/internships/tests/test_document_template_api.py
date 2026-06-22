from datetime import date

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import DocumentTemplate
from users.models import Course, SchoolYear, User


def _mk_user(username: str, email: str, role: str, *, is_staff: bool = False) -> User:
    return User.objects.create_user(
        username=username,
        email=email,
        password="pass",
        role=role,
        is_staff=is_staff,
    )


def _mk_school_year(code: str, *, status_value: str = SchoolYear.STATUS_CLOSED) -> SchoolYear:
    start_year = int(code.split("/")[0])
    return SchoolYear.objects.create(
        code=code,
        starts_on=date(start_year, 9, 1),
        ends_on=date(start_year + 1, 8, 31),
        status=status_value,
    )


def _mk_file(name: str = "template.pdf"):
    return SimpleUploadedFile(name, b"%PDF-1.4\n% valid pdf", content_type="application/pdf")


@pytest.mark.django_db
def test_director_can_list_document_templates_but_cannot_create_or_update():
    director = _mk_user("director_docs", "director_docs@escola.example", "director")
    template = DocumentTemplate.objects.create(
        code="report",
        name="Report",
        file=_mk_file(),
        created_by=director,
    )

    client = APIClient()
    client.force_authenticate(director)

    list_resp = client.get("/api/document-templates/")
    assert list_resp.status_code == status.HTTP_200_OK
    assert list_resp.data["count"] == 1
    assert list_resp.data["results"][0]["id"] == template.id

    create_resp = client.post(
        "/api/document-templates/",
        {
            "code": "plan",
            "name": "Plan",
            "file": _mk_file("plan.pdf"),
        },
        format="multipart",
    )
    assert create_resp.status_code == status.HTTP_403_FORBIDDEN

    patch_resp = client.patch(
        f"/api/document-templates/{template.id}/",
        {"is_active": False},
        format="json",
    )
    assert patch_resp.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_super_director_can_create_and_patch_document_template():
    super_director = _mk_user("super_docs", "super_docs@escola.example", "super_director")
    course = Course.objects.create(name="TGPSI", code="GPSI")
    school_year = _mk_school_year("2030/2031", status_value=SchoolYear.STATUS_ACTIVE)

    client = APIClient()
    client.force_authenticate(super_director)

    create_resp = client.post(
        "/api/document-templates/",
        {
            "code": "internship-plan",
            "name": "Internship Plan",
            "description": "Base institutional template.",
            "file": _mk_file("internship-plan.pdf"),
            "course": str(course.id),
            "school_year": str(school_year.id),
            "is_active": True,
            "is_required": True,
        },
        format="multipart",
    )
    assert create_resp.status_code == status.HTTP_201_CREATED
    assert create_resp.data["code"] == "internship-plan"
    assert create_resp.data["course"] == course.id
    assert create_resp.data["school_year"] == school_year.id
    assert create_resp.data["is_required"] is True
    assert "/document_templates/" in create_resp.data["file"]
    assert "internship-plan" in create_resp.data["file"]

    template = DocumentTemplate.objects.get(pk=create_resp.data["id"])
    assert template.created_by_id == super_director.id

    patch_resp = client.patch(
        f"/api/document-templates/{template.id}/",
        {"is_active": False, "is_required": False, "name": "Internship Plan v2"},
        format="json",
    )
    assert patch_resp.status_code == status.HTTP_200_OK
    assert patch_resp.data["is_active"] is False
    assert patch_resp.data["is_required"] is False
    assert patch_resp.data["name"] == "Internship Plan v2"


@pytest.mark.django_db
def test_document_templates_filter_course_and_school_year_include_globals():
    super_director = _mk_user("super_filter_docs", "super_filter_docs@escola.example", "super_director")
    target_course = Course.objects.create(name="Turismo", code="TUR")
    other_course = Course.objects.create(name="Eletronica", code="ELE")
    target_year = _mk_school_year("2031/2032", status_value=SchoolYear.STATUS_ACTIVE)
    other_year = _mk_school_year("2032/2033")

    global_template = DocumentTemplate.objects.create(
        code="global",
        name="Global",
        file=_mk_file("global.pdf"),
        created_by=super_director,
    )
    course_template = DocumentTemplate.objects.create(
        code="course",
        name="Course",
        file=_mk_file("course.pdf"),
        course=target_course,
        created_by=super_director,
    )
    year_template = DocumentTemplate.objects.create(
        code="year",
        name="Year",
        file=_mk_file("year.pdf"),
        school_year=target_year,
        created_by=super_director,
    )
    exact_template = DocumentTemplate.objects.create(
        code="exact",
        name="Exact",
        file=_mk_file("exact.pdf"),
        course=target_course,
        school_year=target_year,
        created_by=super_director,
    )
    DocumentTemplate.objects.create(
        code="other",
        name="Other",
        file=_mk_file("other.pdf"),
        course=other_course,
        school_year=other_year,
        created_by=super_director,
    )

    client = APIClient()
    client.force_authenticate(super_director)

    resp = client.get(
        "/api/document-templates/",
        {"course": target_course.id, "school_year": target_year.id},
    )

    assert resp.status_code == status.HTTP_200_OK
    returned_ids = {item["id"] for item in resp.data["results"]}
    assert returned_ids == {
        global_template.id,
        course_template.id,
        year_template.id,
        exact_template.id,
    }


@pytest.mark.django_db
def test_document_templates_is_active_filter_and_other_roles_are_blocked():
    admin = _mk_user("platform_docs", "platform_docs@escola.example", "platform_admin", is_staff=True)
    student = _mk_user("student_docs", "student_docs@escola.example", "student")
    active_template = DocumentTemplate.objects.create(
        code="active",
        name="Active",
        file=_mk_file("active.pdf"),
        is_active=True,
        created_by=admin,
    )
    DocumentTemplate.objects.create(
        code="inactive",
        name="Inactive",
        file=_mk_file("inactive.pdf"),
        is_active=False,
        created_by=admin,
    )

    admin_client = APIClient()
    admin_client.force_authenticate(admin)
    active_resp = admin_client.get("/api/document-templates/", {"is_active": "true"})
    assert active_resp.status_code == status.HTTP_200_OK
    assert [item["id"] for item in active_resp.data["results"]] == [active_template.id]

    student_client = APIClient()
    student_client.force_authenticate(student)
    blocked_resp = student_client.get("/api/document-templates/")
    assert blocked_resp.status_code == status.HTTP_403_FORBIDDEN
