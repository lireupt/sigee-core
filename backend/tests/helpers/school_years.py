from __future__ import annotations

from datetime import date

import pytest

from users.models import SchoolYear


DEFAULT_ACTIVE_SCHOOL_YEAR_CODE = "2025/2026"
DEFAULT_ACTIVE_STARTS_ON = date(2025, 9, 1)
DEFAULT_ACTIVE_ENDS_ON = date(2026, 8, 31)


def ensure_active_school_year(
    code: str = DEFAULT_ACTIVE_SCHOOL_YEAR_CODE,
    *,
    starts_on: date = DEFAULT_ACTIVE_STARTS_ON,
    ends_on: date = DEFAULT_ACTIVE_ENDS_ON,
) -> SchoolYear:
    SchoolYear.objects.exclude(code=code).filter(
        status=SchoolYear.STATUS_ACTIVE
    ).update(status=SchoolYear.STATUS_CLOSED)
    year, _ = SchoolYear.objects.update_or_create(
        code=code,
        defaults={
            "starts_on": starts_on,
            "ends_on": ends_on,
            "status": SchoolYear.STATUS_ACTIVE,
        },
    )
    return year


@pytest.fixture(name="active_school_year")
def active_school_year_fixture(db) -> SchoolYear:
    return ensure_active_school_year()
