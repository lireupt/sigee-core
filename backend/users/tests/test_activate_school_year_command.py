from datetime import date

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from users.models import SchoolYear


@pytest.mark.django_db
def test_activate_school_year_promotes_existing_planned():
    SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_PLANNED,
    )

    call_command("activate_school_year", "2025/2026")

    assert SchoolYear.objects.get(code="2025/2026").status == SchoolYear.STATUS_ACTIVE


@pytest.mark.django_db
def test_activate_school_year_demotes_previous_active():
    SchoolYear.objects.create(
        code="OLD",
        starts_on=date(2024, 9, 1),
        ends_on=date(2025, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    SchoolYear.objects.create(
        code="NEW",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_PLANNED,
    )

    call_command("activate_school_year", "NEW")

    assert SchoolYear.objects.get(code="OLD").status == SchoolYear.STATUS_CLOSED
    assert SchoolYear.objects.get(code="NEW").status == SchoolYear.STATUS_ACTIVE


@pytest.mark.django_db
def test_activate_school_year_is_idempotent():
    SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )

    call_command("activate_school_year", "2025/2026")

    assert SchoolYear.objects.filter(status=SchoolYear.STATUS_ACTIVE).count() == 1
    assert SchoolYear.objects.get(code="2025/2026").status == SchoolYear.STATUS_ACTIVE


@pytest.mark.django_db
def test_activate_school_year_creates_when_missing_with_flag():
    call_command(
        "activate_school_year",
        "2025/2026",
        "--create",
        "--starts",
        "2025-09-01",
        "--ends",
        "2026-08-31",
    )

    sy = SchoolYear.objects.get(code="2025/2026")
    assert sy.status == SchoolYear.STATUS_ACTIVE
    assert sy.starts_on == date(2025, 9, 1)
    assert sy.ends_on == date(2026, 8, 31)


@pytest.mark.django_db
def test_activate_school_year_errors_when_missing_without_create_flag():
    with pytest.raises(CommandError):
        call_command("activate_school_year", "MISSING")


@pytest.mark.django_db
def test_activate_school_year_create_requires_starts_and_ends():
    with pytest.raises(CommandError):
        call_command("activate_school_year", "2025/2026", "--create")
