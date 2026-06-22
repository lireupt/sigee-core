import pytest
from rest_framework import status
from rest_framework.test import APIClient

from users.models import DomainEvent, SchoolYear, User


def _mk_user(username: str, email: str, role: str) -> User:
    return User.objects.create_user(username=username, email=email, password="pass", role=role)


@pytest.mark.django_db
def test_platform_admin_can_create_update_activate_close_school_year():
    admin_user = _mk_user("pa_sy", "pa_sy@escola.example", "platform_admin")
    client = APIClient()
    client.force_authenticate(admin_user)

    create_resp = client.post(
        "/api/administrator/school-years/",
        {"code": "2027/2028", "starts_on": "2027-09-01", "ends_on": "2028-08-31"},
        format="json",
    )
    assert create_resp.status_code == status.HTTP_201_CREATED
    school_year_id = create_resp.data["id"]

    patch_resp = client.patch(
        f"/api/administrator/school-years/{school_year_id}/",
        {"code": "2027/2028-A"},
        format="json",
    )
    assert patch_resp.status_code == status.HTTP_200_OK
    assert patch_resp.data["code"] == "2027/2028-A"

    activate_resp = client.post(f"/api/administrator/school-years/{school_year_id}/activate/", {}, format="json")
    assert activate_resp.status_code == status.HTTP_200_OK
    assert activate_resp.data["status"] == SchoolYear.STATUS_ACTIVE

    close_resp = client.post(f"/api/administrator/school-years/{school_year_id}/close/", {}, format="json")
    assert close_resp.status_code == status.HTTP_200_OK
    assert close_resp.data["status"] == SchoolYear.STATUS_CLOSED


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["super_director", "director", "student"])
def test_non_platform_roles_forbidden_from_school_year_management(role):
    actor = _mk_user(f"{role}_sy", f"{role}_sy@escola.example", role)
    year = SchoolYear.objects.create(
        code="2026/2027",
        starts_on="2026-09-01",
        ends_on="2027-08-31",
        status=SchoolYear.STATUS_PLANNED,
    )
    client = APIClient()
    client.force_authenticate(actor)

    assert client.get("/api/administrator/school-years/").status_code == status.HTTP_403_FORBIDDEN
    assert (
        client.post(
            "/api/administrator/school-years/",
            {"code": "2030/2031", "starts_on": "2030-09-01", "ends_on": "2031-08-31"},
            format="json",
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )
    assert client.patch(f"/api/administrator/school-years/{year.id}/", {"code": "X"}, format="json").status_code == status.HTTP_403_FORBIDDEN
    assert client.post(f"/api/administrator/school-years/{year.id}/activate/", {}, format="json").status_code == status.HTTP_403_FORBIDDEN
    assert client.post(f"/api/administrator/school-years/{year.id}/close/", {}, format="json").status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_activate_closes_previous_active_year_and_keeps_single_active():
    admin_user = _mk_user("pa_single", "pa_single@escola.example", "platform_admin")
    old_active = SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    planned = SchoolYear.objects.create(
        code="2026/2027",
        starts_on="2026-09-01",
        ends_on="2027-08-31",
        status=SchoolYear.STATUS_PLANNED,
    )
    client = APIClient()
    client.force_authenticate(admin_user)

    resp = client.post(f"/api/administrator/school-years/{planned.id}/activate/", {}, format="json")
    assert resp.status_code == status.HTTP_200_OK

    old_active.refresh_from_db()
    planned.refresh_from_db()
    assert old_active.status == SchoolYear.STATUS_CLOSED
    assert planned.status == SchoolYear.STATUS_ACTIVE
    assert SchoolYear.objects.filter(status=SchoolYear.STATUS_ACTIVE).count() == 1


@pytest.mark.django_db
def test_invalid_transitions_rejected():
    admin_user = _mk_user("pa_invalid", "pa_invalid@escola.example", "platform_admin")
    planned = SchoolYear.objects.create(
        code="2028/2029",
        starts_on="2028-09-01",
        ends_on="2029-08-31",
        status=SchoolYear.STATUS_PLANNED,
    )
    closed = SchoolYear.objects.create(
        code="2024/2025",
        starts_on="2024-09-01",
        ends_on="2025-08-31",
        status=SchoolYear.STATUS_CLOSED,
    )
    active = SchoolYear.objects.create(
        code="2029/2030",
        starts_on="2029-09-01",
        ends_on="2030-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )

    client = APIClient()
    client.force_authenticate(admin_user)

    close_planned = client.post(f"/api/administrator/school-years/{planned.id}/close/", {}, format="json")
    assert close_planned.status_code == status.HTTP_400_BAD_REQUEST

    activate_closed = client.post(f"/api/administrator/school-years/{closed.id}/activate/", {}, format="json")
    assert activate_closed.status_code == status.HTTP_400_BAD_REQUEST

    patch_active = client.patch(f"/api/administrator/school-years/{active.id}/", {"code": "X"}, format="json")
    assert patch_active.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_activate_and_close_emit_domain_events():
    admin_user = _mk_user("pa_evt_sy", "pa_evt_sy@escola.example", "platform_admin")
    planned = SchoolYear.objects.create(
        code="2031/2032",
        starts_on="2031-09-01",
        ends_on="2032-08-31",
        status=SchoolYear.STATUS_PLANNED,
    )
    client = APIClient()
    client.force_authenticate(admin_user)

    before_activated = DomainEvent.objects.filter(event_type="school_year_activated").count()
    before_closed = DomainEvent.objects.filter(event_type="school_year_closed").count()

    activate_resp = client.post(f"/api/administrator/school-years/{planned.id}/activate/", {}, format="json")
    assert activate_resp.status_code == status.HTTP_200_OK
    close_resp = client.post(f"/api/administrator/school-years/{planned.id}/close/", {}, format="json")
    assert close_resp.status_code == status.HTTP_200_OK

    assert DomainEvent.objects.filter(event_type="school_year_activated").count() == before_activated + 1
    assert DomainEvent.objects.filter(event_type="school_year_closed").count() == before_closed + 1
