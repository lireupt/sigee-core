"""Tests for retroactive correction of an internship's operational start date.

The operational truth of an internship is ``Internship.final_start_date``.
When a student physically starts before the formal regularization in the
system, a director / super director may move ``final_start_date`` to a past
date through the existing ``finalize_schedule`` flow (no parallel endpoint).
Expected days generated in the past are flagged as retroactive and carry a
regularization window so they are not treated as missing (no false absences,
no reminders) until that window closes.
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import (
    FinalPlanningRevision,
    Internship,
    InternshipAssignment,
    InternshipDailyLog,
    InternshipDailyLogEntry,
    InternshipExpectedLogDay,
)
from internships.services.expected_day_reconciliation import (
    reconcile_expected_days_for_assignment,
)
from internships.services.expected_days import generate_expected_days_for_assignment
from internships.services.missing_day_reminders import (
    process_missing_day_reminders_for_assignment,
)
from internships.tests.test_expected_days import (
    _mk_company,
    _mk_course,
    _mk_director,
    _mk_student,
)
from internships.utils.schedule import replace_internship_schedule_days
from tests.helpers.director_scope import assign_super_director_to_course
from users.models import SchoolYear, User

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri"]


def _build(*, final_start, final_end, sy_start, sy_end, slug="retro"):
    school_year = SchoolYear.objects.create(
        code=f"SY-{slug}",
        starts_on=sy_start,
        ends_on=sy_end,
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = _mk_course()
    _, company = _mk_company(course=course, school_year=school_year, slug=slug)
    director = _mk_director(course=course, school_year=school_year, slug=slug)
    super_director = User.objects.create_user(
        username=f"sup_{slug}",
        email=f"sup_{slug}@escola.example",
        role="super_director",
        password="pass",
    )
    assign_super_director_to_course(super_director, course)
    _, enrollment = _mk_student(course=course, school_year=school_year, slug=slug)
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title="Estágio retroativo",
        description="Desc",
        location="Cidade Exemplo",
        slots=1,
        status=Internship.STATUS_APPROVED,
        final_start_date=final_start,
        final_end_date=final_end,
        final_weekdays=WEEKDAYS,
        final_time_start="09:00",
        final_time_end="17:00",
        final_break_minutes=60,
        final_total_minutes=420,
        required_total_minutes=1500,
        final_planning_locked=True,
        final_planning_approved_at=None,
    )
    replace_internship_schedule_days(
        internship,
        "final",
        [
            {"weekday": wd, "expected_hours": Decimal("7.0"), "is_active": True}
            for wd in WEEKDAYS
        ],
    )
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    return internship, assignment, director, super_director


def _finalize_payload(*, final_start_date, final_end_date, **extra):
    payload = {
        "required_total_minutes": 1500,
        "final_start_date": final_start_date.isoformat(),
        "final_end_date": final_end_date.isoformat(),
        "final_time_start": "09:00",
        "final_time_end": "17:00",
        "final_break_minutes": 60,
        "final_total_minutes": 420,
        "final_days": [
            {"weekday": wd, "expected_hours": 7, "is_active": True} for wd in WEEKDAYS
        ],
    }
    payload.update(extra)
    return payload


def _post_finalize(client, internship, payload):
    return client.post(
        f"/api/internships/{internship.id}/finalize_schedule/",
        payload,
        format="json",
    )


def _error_fields(response):
    data = response.data
    error = data.get("error") if isinstance(data, dict) else None
    if isinstance(error, dict) and isinstance(error.get("fields"), dict):
        return error["fields"]
    return data


# --- API-level tests (use real "today") ------------------------------------


@pytest.mark.django_db
def test_director_can_correct_start_date_to_the_past_with_justification():
    today = date.today()
    internship, assignment, director, _ = _build(
        final_start=today + timedelta(days=5),
        final_end=today + timedelta(days=40),
        sy_start=today - timedelta(days=90),
        sy_end=today + timedelta(days=120),
        slug="dir-ok",
    )
    real_start = today - timedelta(days=14)

    client = APIClient()
    client.force_authenticate(user=director)
    response = _post_finalize(
        client,
        internship,
        _finalize_payload(
            final_start_date=real_start,
            final_end_date=today + timedelta(days=40),
            retroactive_correction=True,
            retroactive_regularization_until=(today + timedelta(days=7)).isoformat(),
            reason="Aluno iniciou antes da regularização formal.",
            explicit_edit=True,
        ),
    )

    assert response.status_code == status.HTTP_200_OK
    internship.refresh_from_db()
    assert internship.final_start_date == real_start
    revision = FinalPlanningRevision.objects.filter(internship=internship).first()
    assert revision is not None
    assert "iniciou antes" in revision.reason


@pytest.mark.django_db
def test_super_director_can_correct_start_date_to_the_past_with_justification():
    today = date.today()
    internship, assignment, _, super_director = _build(
        final_start=today + timedelta(days=5),
        final_end=today + timedelta(days=40),
        sy_start=today - timedelta(days=90),
        sy_end=today + timedelta(days=120),
        slug="sup-ok",
    )
    real_start = today - timedelta(days=10)

    client = APIClient()
    client.force_authenticate(user=super_director)
    response = _post_finalize(
        client,
        internship,
        _finalize_payload(
            final_start_date=real_start,
            final_end_date=today + timedelta(days=40),
            retroactive_correction=True,
            retroactive_regularization_until=(today + timedelta(days=7)).isoformat(),
            reason="Regularização tardia da proposta.",
            explicit_edit=True,
        ),
    )

    assert response.status_code == status.HTTP_200_OK
    internship.refresh_from_db()
    assert internship.final_start_date == real_start


@pytest.mark.django_db
def test_retroactive_correction_without_justification_is_rejected():
    today = date.today()
    internship, _, director, _ = _build(
        final_start=today + timedelta(days=5),
        final_end=today + timedelta(days=40),
        sy_start=today - timedelta(days=90),
        sy_end=today + timedelta(days=120),
        slug="no-reason",
    )

    client = APIClient()
    client.force_authenticate(user=director)
    response = _post_finalize(
        client,
        internship,
        _finalize_payload(
            final_start_date=today - timedelta(days=14),
            final_end_date=today + timedelta(days=40),
            retroactive_correction=True,
            retroactive_regularization_until=(today + timedelta(days=7)).isoformat(),
            reason="   ",
            explicit_edit=True,
        ),
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "reason" in _error_fields(response)


@pytest.mark.django_db
def test_retroactive_correction_with_future_date_is_rejected():
    today = date.today()
    internship, _, director, _ = _build(
        final_start=today + timedelta(days=5),
        final_end=today + timedelta(days=40),
        sy_start=today - timedelta(days=90),
        sy_end=today + timedelta(days=120),
        slug="future",
    )

    client = APIClient()
    client.force_authenticate(user=director)
    response = _post_finalize(
        client,
        internship,
        _finalize_payload(
            final_start_date=today + timedelta(days=10),
            final_end_date=today + timedelta(days=40),
            retroactive_correction=True,
            retroactive_regularization_until=(today + timedelta(days=7)).isoformat(),
            reason="Tentativa indevida.",
            explicit_edit=True,
        ),
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "final_start_date" in _error_fields(response)


@pytest.mark.django_db
def test_retroactive_correction_outside_school_year_is_rejected():
    today = date.today()
    sy_start = today - timedelta(days=30)
    internship, _, director, _ = _build(
        final_start=today + timedelta(days=5),
        final_end=today + timedelta(days=40),
        sy_start=sy_start,
        sy_end=today + timedelta(days=120),
        slug="outside-sy",
    )

    client = APIClient()
    client.force_authenticate(user=director)
    response = _post_finalize(
        client,
        internship,
        _finalize_payload(
            final_start_date=sy_start - timedelta(days=5),
            final_end_date=today + timedelta(days=40),
            retroactive_correction=True,
            retroactive_regularization_until=(today + timedelta(days=7)).isoformat(),
            reason="Data fora do ano letivo.",
            explicit_edit=True,
        ),
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "final_start_date" in _error_fields(response)


@pytest.mark.django_db
def test_retroactive_correction_generates_past_days_not_marked_missing():
    today = date.today()
    internship, assignment, director, _ = _build(
        final_start=today + timedelta(days=5),
        final_end=today + timedelta(days=40),
        sy_start=today - timedelta(days=90),
        sy_end=today + timedelta(days=120),
        slug="generated",
    )
    real_start = today - timedelta(days=14)

    client = APIClient()
    client.force_authenticate(user=director)
    response = _post_finalize(
        client,
        internship,
        _finalize_payload(
            final_start_date=real_start,
            final_end_date=today + timedelta(days=40),
            retroactive_correction=True,
            retroactive_regularization_until=(today + timedelta(days=7)).isoformat(),
            reason="Início real anterior.",
            explicit_edit=True,
        ),
    )

    assert response.status_code == status.HTTP_200_OK
    past_days = InternshipExpectedLogDay.objects.filter(
        assignment=assignment, expected_date__lt=today
    )
    assert past_days.exists()
    assert all(row.created_by_retroactive_planning for row in past_days)
    # Within the regularization window they must not be treated as absences.
    assert not past_days.filter(status=InternshipExpectedLogDay.STATUS_MISSING).exists()


# --- Deterministic service-level tests (control "today" explicitly) ---------


def _setup_retroactive_window(slug):
    """Build an assignment whose past expected days are flagged retroactive.

    Uses a fixed reference date so the regularization window can be exercised
    deterministically regardless of the wall clock.
    """
    ref_today = date(2026, 6, 3)
    until = date(2026, 6, 10)  # ref_today + 7
    internship, assignment, director, super_director = _build(
        final_start=date(2026, 5, 18),
        final_end=date(2026, 7, 31),
        sy_start=date(2026, 1, 1),
        sy_end=date(2026, 12, 31),
        slug=slug,
    )
    # The accepted-assignment save hook already generated (un-flagged) days for
    # the past range; regenerate them as a retroactive correction instead.
    InternshipExpectedLogDay.objects.filter(assignment=assignment).delete()
    generate_expected_days_for_assignment(
        assignment,
        refresh=True,
        retroactive_until=until,
        retroactive_reason="Início real anterior.",
        today=ref_today,
    )
    return assignment, ref_today, until


@pytest.mark.django_db
def test_retroactive_days_stay_pending_inside_regularization_window():
    assignment, ref_today, _ = _setup_retroactive_window("window-in")

    reconcile_expected_days_for_assignment(assignment, today=ref_today)

    retro_day = InternshipExpectedLogDay.objects.get(
        assignment=assignment, expected_date=date(2026, 5, 18)
    )
    assert retro_day.created_by_retroactive_planning is True
    assert retro_day.status == InternshipExpectedLogDay.STATUS_PENDING
    assert not InternshipExpectedLogDay.objects.filter(
        assignment=assignment,
        expected_date__lt=ref_today,
        status=InternshipExpectedLogDay.STATUS_MISSING,
    ).exists()


@pytest.mark.django_db
def test_no_reminders_during_regularization_window():
    assignment, ref_today, _ = _setup_retroactive_window("window-reminder")

    reminder = process_missing_day_reminders_for_assignment(assignment, today=ref_today)

    assert reminder is None


@pytest.mark.django_db
def test_retroactive_days_become_missing_after_window_expires():
    assignment, _, until = _setup_retroactive_window("window-expired")
    after = until + timedelta(days=3)

    reconcile_expected_days_for_assignment(assignment, today=after)

    retro_day = InternshipExpectedLogDay.objects.get(
        assignment=assignment, expected_date=date(2026, 5, 18)
    )
    assert retro_day.status == InternshipExpectedLogDay.STATUS_MISSING
    # And reminders resume once the window has closed.
    reminder = process_missing_day_reminders_for_assignment(assignment, today=after)
    assert reminder is not None


@pytest.mark.django_db
def test_existing_daily_log_entries_are_preserved_and_days_not_duplicated():
    assignment, ref_today, until = _setup_retroactive_window("preserve")

    # Student backfills one retroactive day during the window.
    daily_log = InternshipDailyLog.objects.get(assignment=assignment)
    target = InternshipExpectedLogDay.objects.get(
        assignment=assignment, expected_date=date(2026, 5, 18)
    )
    entry = InternshipDailyLogEntry.objects.create(
        daily_log=daily_log,
        assignment=assignment,
        entry_date=date(2026, 5, 18),
        hours=7,
        activities_summary="Trabalho realizado.",
        expected_day=target,
    )

    count_before = InternshipExpectedLogDay.objects.filter(assignment=assignment).count()

    # Re-run generation (idempotent) — must not duplicate days nor drop the
    # day that already carries a real entry.
    generate_expected_days_for_assignment(
        assignment,
        refresh=False,
        retroactive_until=until,
        retroactive_reason="Início real anterior.",
        today=ref_today,
    )

    count_after = InternshipExpectedLogDay.objects.filter(assignment=assignment).count()
    assert count_after == count_before
    assert InternshipDailyLogEntry.objects.filter(pk=entry.pk).exists()
    target.refresh_from_db()
    assert target.entry_id == entry.id


# --- Retroactive correction with existing daily-log entries (API) -----------


def _build_with_existing_entry(slug):
    """Build an accepted assignment that already has one real daily-log entry.

    The internship starts a week ago so at least one planned day sits in the
    past and can carry a submitted summary.
    """
    today = date.today()
    internship, assignment, director, super_director = _build(
        final_start=today - timedelta(days=7),
        final_end=today + timedelta(days=30),
        sy_start=today - timedelta(days=120),
        sy_end=today + timedelta(days=120),
        slug=slug,
    )
    daily_log = InternshipDailyLog.objects.get(assignment=assignment)
    target = (
        InternshipExpectedLogDay.objects.filter(
            assignment=assignment, expected_date__lte=today
        )
        .order_by("expected_date")
        .first()
    )
    assert target is not None
    entry = InternshipDailyLogEntry.objects.create(
        daily_log=daily_log,
        assignment=assignment,
        entry_date=target.expected_date,
        hours=7,
        activities_summary="Trabalho realizado.",
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
        expected_day=target,
    )
    return internship, assignment, director, super_director, target, entry


@pytest.mark.django_db
def test_retroactive_correction_allowed_with_existing_entries_and_preserves_history():
    today = date.today()
    internship, assignment, director, _, target, entry = _build_with_existing_entry(
        "exec-ok"
    )
    old_start = internship.final_start_date
    new_start = old_start - timedelta(days=14)

    dates_before = set(
        InternshipExpectedLogDay.objects.filter(assignment=assignment).values_list(
            "expected_date", flat=True
        )
    )

    client = APIClient()
    client.force_authenticate(user=director)
    response = _post_finalize(
        client,
        internship,
        _finalize_payload(
            final_start_date=new_start,
            final_end_date=internship.final_end_date,
            retroactive_correction=True,
            retroactive_regularization_until=(today + timedelta(days=7)).isoformat(),
            reason="Aluno começou antes, já com sumários submetidos.",
            explicit_edit=True,
        ),
    )

    assert response.status_code == status.HTTP_200_OK
    internship.refresh_from_db()
    assert internship.final_start_date == new_start

    # Existing entry and its expected day are untouched.
    assert InternshipDailyLogEntry.objects.filter(pk=entry.pk).exists()
    target.refresh_from_db()
    assert target.entry_id == entry.id
    assert target.created_by_retroactive_planning is False

    dates_after = set(
        InternshipExpectedLogDay.objects.filter(assignment=assignment).values_list(
            "expected_date", flat=True
        )
    )
    # No day is lost (history preserved) and the only new days are earlier ones.
    assert dates_before <= dates_after
    new_dates = dates_after - dates_before
    assert new_dates
    assert all(d < old_start for d in new_dates)
    # No duplicates were created.
    assert InternshipExpectedLogDay.objects.filter(assignment=assignment).count() == len(
        dates_after
    )


@pytest.mark.django_db
def test_changing_schedule_with_existing_entries_stays_blocked():
    today = date.today()
    internship, assignment, director, _, _, _ = _build_with_existing_entry("exec-block")
    new_start = internship.final_start_date - timedelta(days=14)

    client = APIClient()
    client.force_authenticate(user=director)
    # Pull the start date earlier (allowed) BUT also change the working days and
    # times (not allowed while real summaries exist).
    payload = _finalize_payload(
        final_start_date=new_start,
        final_end_date=internship.final_end_date,
        retroactive_correction=True,
        retroactive_regularization_until=(today + timedelta(days=7)).isoformat(),
        reason="Tentativa de mexer no horário.",
        explicit_edit=True,
    )
    payload["final_time_start"] = "10:00"
    payload["final_days"] = [
        {"weekday": wd, "expected_hours": 6, "is_active": True}
        for wd in ["mon", "wed"]
    ]

    response = _post_finalize(client, internship, payload)

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    internship.refresh_from_db()
    # Nothing changed: the start date was not moved.
    assert internship.final_start_date == today - timedelta(days=7)
