import pytest
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.exceptions import ValidationError as DRFValidationError

from users.models import SchoolYear
from users.services.company_course_scopes import resolve_company_scope_school_year
from users.utils.school_years import ActiveSchoolYearResolutionError


class _StubRequest:
    """Minimal request double exposing the attributes the resolver reads."""

    def __init__(self, query_params=None, data=None):
        self.query_params = query_params or {}
        self.data = data or {}


def _make_school_year(code="2025/2026", status=SchoolYear.STATUS_ACTIVE):
    year, _ = SchoolYear.objects.get_or_create(
        code=code,
        defaults={
            "starts_on": "2025-09-01",
            "ends_on": "2026-07-31",
            "status": status,
        },
    )
    return year


@pytest.mark.django_db
def test_uses_explicit_request_school_year():
    """1. A valid school year supplied on the request is the one returned."""
    SchoolYear.objects.all().delete()
    target = _make_school_year(code="2024/2025", status=SchoolYear.STATUS_CLOSED)
    _make_school_year(code="2025/2026", status=SchoolYear.STATUS_ACTIVE)

    request = _StubRequest(query_params={"school_year": "2024/2025"})

    assert resolve_company_scope_school_year(request=request) == target


@pytest.mark.django_db
def test_falls_back_to_active_year_when_no_explicit_year():
    """2. With no explicit year and allow_active_fallback=True, the active year is used."""
    SchoolYear.objects.all().delete()
    active = _make_school_year(code="2025/2026", status=SchoolYear.STATUS_ACTIVE)

    request = _StubRequest(query_params={})

    assert resolve_company_scope_school_year(request=request, allow_active_fallback=True) == active


@pytest.mark.django_db
def test_active_fallback_used_when_request_is_absent():
    """2b. The active-year fallback branch also resolves when no request is given."""
    SchoolYear.objects.all().delete()
    active = _make_school_year(code="2025/2026", status=SchoolYear.STATUS_ACTIVE)

    assert resolve_company_scope_school_year(request=None, allow_active_fallback=True) == active


@pytest.mark.django_db
def test_raises_controlled_validation_error_when_no_year_available():
    """3. No resolvable year yields a controlled Django ValidationError, not a leak."""
    SchoolYear.objects.all().delete()

    request = _StubRequest(query_params={})

    with pytest.raises(DjangoValidationError):
        resolve_company_scope_school_year(request=request, allow_active_fallback=True)


@pytest.mark.django_db
def test_unexpected_error_in_request_branch_is_not_silenced(monkeypatch):
    """4. An unexpected error from get_effective_school_year propagates instead of
    being masked as the controlled 'Ano letivo obrigatório' ValidationError."""

    def boom(_request):
        raise RuntimeError("unexpected boom")

    monkeypatch.setattr(
        "users.services.company_course_scopes.get_effective_school_year",
        boom,
    )

    request = _StubRequest(query_params={})
    with pytest.raises(RuntimeError, match="unexpected boom"):
        resolve_company_scope_school_year(request=request, allow_active_fallback=True)


@pytest.mark.django_db
def test_unexpected_error_in_active_fallback_is_not_silenced(monkeypatch):
    """4b. An unexpected error from the active-year fallback also propagates."""

    def boom():
        raise RuntimeError("unexpected boom")

    monkeypatch.setattr(
        "users.services.company_course_scopes.get_active_school_year",
        boom,
    )

    with pytest.raises(RuntimeError, match="unexpected boom"):
        resolve_company_scope_school_year(request=None, allow_active_fallback=True)


@pytest.mark.django_db
def test_controlled_validation_error_from_request_branch_is_swallowed(monkeypatch):
    """The expected DRF ValidationError from the request branch must still be
    swallowed so the resolver can fall through to the active-year fallback."""

    def raise_drf(_request):
        raise DRFValidationError({"school_year": "Ano letivo inválido."})

    monkeypatch.setattr(
        "users.services.company_course_scopes.get_effective_school_year",
        raise_drf,
    )

    SchoolYear.objects.all().delete()
    active = _make_school_year(code="2025/2026", status=SchoolYear.STATUS_ACTIVE)

    request = _StubRequest(query_params={})
    assert resolve_company_scope_school_year(request=request, allow_active_fallback=True) == active
