"""Students are never blocked by consent (spec tests 5, 6, 10)."""

from __future__ import annotations

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from consents.tests.factories import (
    make_adult_required_consent,
    make_guardian_document,
    make_user,
)
from users.models import StudentProfile


@pytest.mark.django_db
def test_student_without_guardian_consent_keeps_normal_access():
    """Spec 5: student without parental consent keeps normal access."""
    make_guardian_document()  # active, applies to students
    student = make_user("stud_normal_access", "stud_normal_access@escola.example", "student")
    StudentProfile.objects.create(user=student)

    client = APIClient()
    client.force_authenticate(user=student)
    me = client.get("/api/me/")

    assert me.status_code == status.HTTP_200_OK
    assert me.data["requires_consent_modal"] is False
    assert me.data["has_pending_required_consents"] is False
    assert me.data["can_access_operational_area"] is True
    # Informative status only.
    assert me.data["student_guardian_consent_status"] == "pending"


@pytest.mark.django_db
def test_student_never_receives_blocking_modal_even_with_required_docs():
    """Spec 6: even with an active required adult doc, the student is free."""
    make_adult_required_consent()  # required, adult-only
    make_guardian_document()
    student = make_user("stud_no_modal", "stud_no_modal@escola.example", "student")

    client = APIClient()
    client.force_authenticate(user=student)

    me = client.get("/api/me/")
    assert me.data["requires_consent_modal"] is False
    assert me.data["can_access_operational_area"] is True

    pending = client.get("/api/consents/pending/")
    assert pending.status_code == status.HTTP_200_OK
    assert pending.data["has_pending_required_consents"] is False
    assert pending.data["requires_blocking_modal"] is False
    assert pending.data["pending_required_consents"] == []


@pytest.mark.django_db
def test_missing_guardian_document_does_not_block_student():
    """Spec 10: absence of a signed document never blocks the student."""
    # No guardian document at all → status is None (not applicable), still free.
    student = make_user("stud_no_doc", "stud_no_doc@escola.example", "student")

    client = APIClient()
    client.force_authenticate(user=student)
    me = client.get("/api/me/")

    assert me.data["requires_consent_modal"] is False
    assert me.data["can_access_operational_area"] is True
    assert me.data["student_guardian_consent_status"] is None
