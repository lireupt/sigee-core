import pytest
from django.contrib import admin
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from tests.helpers.school_years import ensure_active_school_year
from users.models import SchoolYear, User


@pytest.mark.django_db
def test_school_year_registered_in_admin():
    assert SchoolYear in admin.site._registry


@pytest.mark.django_db
def test_context_endpoint_returns_active_school_year():
    ensure_active_school_year()
    user = User.objects.create_user(username="ctx", email="ctx@escola.example", role="director", password="pass")
    client = APIClient()
    client.force_authenticate(user=user)

    resp = client.get("/api/context/")
    assert resp.status_code == status.HTTP_200_OK
    payload = resp.data.get("active_school_year", {})
    assert payload.get("code") == "2025/2026"
    assert payload.get("status") == SchoolYear.STATUS_ACTIVE


@pytest.mark.django_db
def test_context_endpoint_returns_setup_payload_when_no_resolvable_year():
    SchoolYear.objects.create(
        code="2019/2020",
        starts_on="2019-09-01",
        ends_on="2020-08-31",
        status=SchoolYear.STATUS_PLANNED,
    )
    SchoolYear.objects.create(
        code="2030/2031",
        starts_on="2030-09-01",
        ends_on="2031-08-31",
        status=SchoolYear.STATUS_PLANNED,
    )
    user = User.objects.create_user(username="ctx2", email="ctx2@escola.example", role="director", password="pass")
    client = APIClient()
    client.force_authenticate(user=user)

    resp = client.get("/api/context/")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data.get("active_school_year") is None
    assert resp.data.get("has_active_school_year") is False
    assert resp.data.get("requires_setup") is True


@pytest.mark.django_db
@override_settings(REQUIRE_ACTIVE_SCHOOL_YEAR=True)
def test_context_endpoint_returns_setup_payload_when_no_active_even_if_today_falls_in_planned_year():
    today = timezone.localdate()
    SchoolYear.objects.create(
        code=f"{today.year}/{today.year + 1}",
        starts_on=today.replace(month=1, day=1),
        ends_on=today.replace(month=12, day=31),
        status=SchoolYear.STATUS_PLANNED,
    )
    user = User.objects.create_user(username="ctx3", email="ctx3@escola.example", role="director", password="pass")
    client = APIClient()
    client.force_authenticate(user=user)

    resp = client.get("/api/context/")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data.get("active_school_year") is None
    assert resp.data.get("requires_setup") is True


@pytest.mark.django_db
@override_settings(REQUIRE_ACTIVE_SCHOOL_YEAR=False)
def test_context_endpoint_uses_fallback_when_no_active_and_setting_disabled():
    today = timezone.localdate()
    school_year = SchoolYear.objects.create(
        code=f"{today.year}/{today.year + 1}",
        starts_on=today.replace(month=1, day=1),
        ends_on=today.replace(month=12, day=31),
        status=SchoolYear.STATUS_PLANNED,
    )
    user = User.objects.create_user(username="ctx4", email="ctx4@escola.example", role="director", password="pass")
    client = APIClient()
    client.force_authenticate(user=user)

    resp = client.get("/api/context/")
    assert resp.status_code == status.HTTP_200_OK
    payload = resp.data.get("active_school_year", {})
    assert payload.get("id") == school_year.id
    assert payload.get("code") == school_year.code


@pytest.mark.django_db
def test_context_endpoint_on_fresh_install_returns_setup_flag_for_admin():
    admin_user = User.objects.create_user(
        username="fresh_admin",
        email="admin@escola.example",
        role="platform_admin",
        password="pass",
    )
    admin_user.is_staff = True
    admin_user.save(update_fields=["is_staff"])

    client = APIClient()
    client.force_authenticate(user=admin_user)

    resp = client.get("/api/context/")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data.get("active_school_year") is None
    assert resp.data.get("has_active_school_year") is False
    assert resp.data.get("requires_setup") is True
    assert SchoolYear.objects.count() == 0


@pytest.mark.django_db
def test_school_years_list_returns_active_year_for_authenticated_user():
    active = ensure_active_school_year()
    SchoolYear.objects.create(
        code="2024/2025",
        starts_on="2024-09-01",
        ends_on="2025-08-31",
        status=SchoolYear.STATUS_CLOSED,
    )
    user = User.objects.create_user(username="years", email="years@escola.example", role="director", password="pass")
    client = APIClient()
    client.force_authenticate(user=user)

    resp = client.get("/api/school-years/")
    assert resp.status_code == status.HTTP_200_OK
    assert isinstance(resp.data, list)
    assert any(item.get("id") == active.id for item in resp.data)


@pytest.mark.django_db
def test_school_years_list_orders_active_first_then_start_desc():
    SchoolYear.objects.create(
        code="2022/2023",
        starts_on="2022-09-01",
        ends_on="2023-08-31",
        status=SchoolYear.STATUS_CLOSED,
    )
    SchoolYear.objects.create(
        code="2024/2025",
        starts_on="2024-09-01",
        ends_on="2025-08-31",
        status=SchoolYear.STATUS_PLANNED,
    )
    ensure_active_school_year()
    user = User.objects.create_user(username="ordering", email="ordering@escola.example", role="director", password="pass")
    client = APIClient()
    client.force_authenticate(user=user)

    resp = client.get("/api/school-years/")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data[0]["status"] == SchoolYear.STATUS_ACTIVE
    assert [item["code"] for item in resp.data[1:]] == ["2024/2025", "2022/2023"]


@pytest.mark.django_db
def test_school_years_list_requires_authentication():
    ensure_active_school_year()
    client = APIClient()
    resp = client.get("/api/school-years/")
    assert resp.status_code == status.HTTP_401_UNAUTHORIZED
