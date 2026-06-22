from datetime import date
from io import StringIO

import pytest
from django.core.management import call_command
from django.test import override_settings

from users.models import SchoolYear


@pytest.mark.django_db
@override_settings(REQUIRE_ACTIVE_SCHOOL_YEAR=True)
def test_smoke_production_readiness_success_with_single_active_year():
    SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    out = StringIO()
    err = StringIO()

    call_command("smoke_production_readiness", stdout=out, stderr=err)
    output = out.getvalue()

    assert "[OK] Database connectivity" in output
    assert "[OK] Active SchoolYear count=1 (strict)" in output
    assert "[OK] Resolver get_active_school_year -> 2025/2026" in output
    assert "[OK] Production readiness smoke checks passed." in output


@pytest.mark.django_db
@override_settings(REQUIRE_ACTIVE_SCHOOL_YEAR=True)
def test_smoke_production_readiness_fails_when_no_active_year_in_strict_mode():
    SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_PLANNED,
    )
    out = StringIO()
    err = StringIO()

    with pytest.raises(SystemExit) as exc:
        call_command("smoke_production_readiness", stdout=out, stderr=err)

    assert exc.value.code == 2
    stderr_output = err.getvalue()
    assert "Active SchoolYear count=0 (strict)" in stderr_output
    assert "Configuration readiness checks failed." in stderr_output
