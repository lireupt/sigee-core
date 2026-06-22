from datetime import date, timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.utils import timezone

from internships.models import AssignmentDocument, InternshipAssignment
from internships.services.assignment_retention import (
    archive_expired_completed_assignments,
    calculate_assignment_retention_expiry,
    delete_assignment_data,
)
from internships.services import assignment_lifecycle
from internships.services.assignment_lifecycle import transition_assignment_status
from internships.tests.test_final_daily_log_map_api import (
    _link_user_to_course,
    _mk_assignment_scope,
)
from users.models import Course, DomainEvent, SchoolYear, User


def _mk_scope(slug="retention"):
    school_year = SchoolYear.objects.create(
        code=f"2060/2061-{slug}",
        starts_on=date(2060, 9, 1),
        ends_on=date(2061, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name=f"Curso {slug}", code=f"RET{slug[-1]}")
    director = User.objects.create_user(
        username=f"dir_{slug}",
        email=f"dir_{slug}@escola.example",
        role="director",
        password="pass",
    )
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug=slug, course=course, school_year=school_year, director=director)
    return school_year, course, director, assignment


def _mk_file(name="documento.pdf"):
    return SimpleUploadedFile(name, b"%PDF-1.4\n% valid pdf", content_type="application/pdf")


@pytest.mark.django_db
def test_retention_expiry_uses_end_of_school_year_plus_configured_months(settings):
    settings.ASSIGNMENT_RETENTION_MONTHS = 12
    school_year, _course, _director, assignment = _mk_scope("retention1")

    expires_at = calculate_assignment_retention_expiry(assignment)

    assert expires_at.date() == date(school_year.ends_on.year + 1, school_year.ends_on.month, school_year.ends_on.day)
    assert timezone.is_aware(expires_at)


@pytest.mark.django_db
def test_completion_transition_sets_retention_expiry(monkeypatch, settings):
    settings.ASSIGNMENT_RETENTION_MONTHS = 12
    school_year, _course, director, assignment = _mk_scope("retention2")
    # Este teste valida que a transição para CONCLUÍDO define a expiração de
    # retenção; contorna a prontidão de conclusão (checklist) para se focar nisso.
    monkeypatch.setattr(
        assignment_lifecycle,
        "get_completion_checklist_blocking_items",
        lambda _assignment: ({"can_complete_now": True}, []),
    )

    updated = transition_assignment_status(
        assignment=assignment,
        actor=director,
        target_status=InternshipAssignment.STATUS_COMPLETED,
    )

    assert updated.status == InternshipAssignment.STATUS_COMPLETED
    assert updated.retention_expires_at.date() == date(school_year.ends_on.year + 1, school_year.ends_on.month, school_year.ends_on.day)


@pytest.mark.django_db
def test_archive_command_marks_only_expired_completed_assignments():
    school_year, course, director, expired = _mk_scope("retention3")
    future = _mk_assignment_scope(slug="retention4", course=course, school_year=school_year, director=director)
    now = timezone.now()
    expired.status = InternshipAssignment.STATUS_COMPLETED
    expired.retention_expires_at = now - timedelta(days=1)
    expired.save(update_fields=["status", "retention_expires_at"])
    future.status = InternshipAssignment.STATUS_COMPLETED
    future.retention_expires_at = now + timedelta(days=1)
    future.save(update_fields=["status", "retention_expires_at"])

    result = archive_expired_completed_assignments(now=now)
    expired.refresh_from_db()
    future.refresh_from_db()

    assert result["archived"] == 1
    assert expired.archived_at is not None
    assert future.archived_at is None
    assert DomainEvent.objects.filter(event_type="assignment_archived", entity_id=str(expired.id)).exists()


@pytest.mark.django_db
def test_archive_management_command_is_non_destructive(capsys):
    _school_year, _course, director, assignment = _mk_scope("retention5")
    assignment.status = InternshipAssignment.STATUS_CLOSED_EARLY
    assignment.retention_expires_at = timezone.now() - timedelta(days=1)
    assignment.save(update_fields=["status", "retention_expires_at"])
    document = AssignmentDocument.objects.create(
        assignment=assignment,
        name="Documento retido",
        file=_mk_file(),
        uploaded_by=director,
    )

    call_command("archive_completed_assignments")
    assignment.refresh_from_db()

    assert assignment.archived_at is not None
    assert InternshipAssignment.objects.filter(pk=assignment.pk).exists()
    assert AssignmentDocument.objects.filter(pk=document.pk).exists()
    output = capsys.readouterr().out
    assert "archived=1" in output


@pytest.mark.django_db
def test_delete_assignment_data_is_future_hook_only():
    with pytest.raises(NotImplementedError):
        delete_assignment_data("00000000-0000-0000-0000-000000000000")
