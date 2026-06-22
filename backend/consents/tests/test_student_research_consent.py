"""Documental management of the student guardian authorization.

Covers spec tests 7 (student cannot alter), 8 (DC scope), 9 (SuperDC scope),
11 (upload validation). The student is never blocked by any of this.
"""

from __future__ import annotations

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from consents.models import StudentResearchConsent
from consents.tests.factories import (
    bogus_executable,
    make_guardian_document,
    make_user,
    valid_pdf,
)
from tests.helpers.director_scope import assign_director_to_course, ensure_class_group
from users.models import (
    Course,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
)


def _make_year():
    return SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )


def _enroll(student, course, year, *, class_group_ref=None, class_group="A", curricular_year=2):
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name, school_year=year.code)
    StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=year,
        course=course,
        class_group=class_group,
        class_group_ref=class_group_ref,
        curricular_year=curricular_year,
    )
    return profile


@pytest.mark.django_db
def test_director_manages_research_consent_only_within_scope():
    """Spec 8: a DC manages documental consent for in-scope students only."""
    make_guardian_document()
    year = _make_year()
    course_a = Course.objects.create(name="GPSI", code="GPSI")
    course_b = Course.objects.create(name="MEC", code="MEC")
    director = make_user("dir_rc_scope", "dir_rc_scope@escola.example", "director")
    assignment = assign_director_to_course(director, course_a, school_year=year, curricular_year=2, class_group_code="A")

    student_in = make_user("stud_rc_in", "stud_rc_in@escola.example", "student")
    _enroll(student_in, course_a, year, class_group_ref=assignment.class_group, class_group="A")
    student_out = make_user("stud_rc_out", "stud_rc_out@escola.example", "student")
    _enroll(student_out, course_b, year, class_group="B")

    client = APIClient()
    client.force_authenticate(user=director)

    resp_in = client.post(
        f"/api/students/{student_in.id}/research-consent/",
        {"status": "collected", "guardian_name": "Maria Silva", "guardian_email": "maria@exemplo.pt"},
        format="json",
    )
    assert resp_in.status_code == status.HTTP_201_CREATED
    assert resp_in.data["status"] == "collected"
    assert resp_in.data["guardian_name"] == "Maria Silva"
    assert resp_in.data["blocks_access"] is False
    assert resp_in.data["collected_by"]["email"] == director.email

    resp_out = client.post(
        f"/api/students/{student_out.id}/research-consent/",
        {"status": "collected", "guardian_name": "Outro"},
        format="json",
    )
    assert resp_out.status_code == status.HTTP_403_FORBIDDEN
    assert not StudentResearchConsent.objects.filter(student=student_out).exists()


@pytest.mark.django_db
def test_super_director_manages_research_consent_globally():
    """Spec 9: a SuperDC manages within scope, which is platform-global."""
    make_guardian_document()
    year = _make_year()
    course_a = Course.objects.create(name="GPSI", code="GPSI")
    course_b = Course.objects.create(name="MEC", code="MEC")
    super_director = make_user("sup_rc", "sup_rc@escola.example", "super_director")
    group = OperationalGroup.objects.create(name="Grupo SDC RC", is_active=True)
    OperationalGroupMembership.objects.create(
        group=group, user=super_director, role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR
    )
    OperationalGroupCourse.objects.create(group=group, course=course_a)

    # Student in a course the SuperDC does not explicitly supervise.
    student = make_user("stud_rc_global", "stud_rc_global@escola.example", "student")
    _enroll(student, course_b, year, class_group="B")

    client = APIClient()
    client.force_authenticate(user=super_director)
    resp = client.patch(
        f"/api/students/{student.id}/research-consent/",
        {"status": "collected", "guardian_phone": "910000000"},
        format="json",
    )
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["status"] == "collected"
    assert resp.data["guardian_phone"] == "910000000"


@pytest.mark.django_db
def test_student_cannot_alter_own_guardian_authorization():
    """Spec 7: the student can view a simple status but cannot change it."""
    make_guardian_document()
    year = _make_year()
    course = Course.objects.create(name="GPSI", code="GPSI")
    student = make_user("stud_rc_self", "stud_rc_self@escola.example", "student")
    _enroll(student, course, year, class_group="A")

    client = APIClient()
    client.force_authenticate(user=student)

    # Read-only view of the simple status is allowed.
    read = client.get(f"/api/students/{student.id}/research-consent/")
    assert read.status_code == status.HTTP_200_OK
    assert read.data["blocks_access"] is False
    assert "status" in read.data

    # Mutations are forbidden.
    post = client.post(
        f"/api/students/{student.id}/research-consent/",
        {"status": "collected"},
        format="json",
    )
    assert post.status_code == status.HTTP_403_FORBIDDEN
    patch = client.patch(
        f"/api/students/{student.id}/research-consent/",
        {"status": "revoked"},
        format="json",
    )
    assert patch.status_code == status.HTTP_403_FORBIDDEN
    assert not StudentResearchConsent.objects.filter(student=student).exists()


@pytest.mark.django_db
def test_signed_document_upload_validates_type():
    """Spec 11: signed-document upload uses the shared upload validators."""
    make_guardian_document()
    year = _make_year()
    course = Course.objects.create(name="GPSI", code="GPSI")
    director = make_user("dir_rc_upload", "dir_rc_upload@escola.example", "director")
    assignment = assign_director_to_course(director, course, school_year=year, curricular_year=2, class_group_code="A")
    student = make_user("stud_rc_upload", "stud_rc_upload@escola.example", "student")
    _enroll(student, course, year, class_group_ref=assignment.class_group, class_group="A")

    client = APIClient()
    client.force_authenticate(user=director)

    bad = client.post(
        f"/api/students/{student.id}/research-consent/",
        {"status": "collected", "document_file": bogus_executable()},
        format="multipart",
    )
    assert bad.status_code == status.HTTP_400_BAD_REQUEST
    # The project's exception handler nests field errors under error.fields.
    assert "document_file" in bad.data.get("error", {}).get("fields", {})

    good = client.post(
        f"/api/students/{student.id}/research-consent/",
        {"status": "collected", "consent_method": "paper_signed", "document_file": valid_pdf()},
        format="multipart",
    )
    assert good.status_code == status.HTTP_201_CREATED
    assert good.data["document_file"] is not None
    assert good.data["consent_method"] == "paper_signed"

    record = StudentResearchConsent.objects.get(student=student)
    assert record.document_file
    assert record.collected_by_id == director.id


@pytest.mark.django_db
def test_research_consent_does_not_block_student_dashboard_or_me():
    """Spec 10: documental state never blocks the student's normal access."""
    make_guardian_document()
    year = _make_year()
    course = Course.objects.create(name="GPSI", code="GPSI")
    director = make_user("dir_rc_block", "dir_rc_block@escola.example", "director")
    assignment = assign_director_to_course(director, course, school_year=year, curricular_year=2, class_group_code="A")
    student = make_user("stud_rc_block", "stud_rc_block@escola.example", "student")
    _enroll(student, course, year, class_group_ref=assignment.class_group, class_group="A")

    # DC marks it as still pending — the student must remain unblocked.
    dc_client = APIClient()
    dc_client.force_authenticate(user=director)
    dc_client.patch(
        f"/api/students/{student.id}/research-consent/",
        {"status": "pending"},
        format="json",
    )

    student_client = APIClient()
    student_client.force_authenticate(user=student)
    me = student_client.get("/api/me/")
    assert me.data["requires_consent_modal"] is False
    assert me.data["can_access_operational_area"] is True
    assert me.data["student_guardian_consent_status"] == "pending"
