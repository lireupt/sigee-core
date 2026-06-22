import pytest
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from users.models import User


@pytest.mark.django_db
def test_administrator_namespace_routes_resolve_under_api_administrator():
    expected = {
        "platform-super-directors-list": "/api/administrator/super-directors/",
        "platform-super-directors-grant": "/api/administrator/super-directors/grant/",
        "platform-super-directors-promote-alias": "/api/administrator/promote/super-director/",
        "platform-super-directors-invite": "/api/administrator/super-directors/invite/",
        "platform-super-directors-invite-alias": "/api/administrator/invites/super-director/",
        "platform-admin-school-years": "/api/administrator/school-years/",
    }
    for name, url in expected.items():
        assert reverse(name) == url

    parametric = {
        "platform-admin-school-year-detail": "/api/administrator/school-years/1/",
        "platform-admin-school-year-activate": "/api/administrator/school-years/1/activate/",
        "platform-admin-school-year-close": "/api/administrator/school-years/1/close/",
    }
    for name, url in parametric.items():
        assert reverse(name, args=[1]) == url


@pytest.mark.django_db
def test_legacy_api_admin_namespace_returns_404():
    admin_user = User.objects.create_user(
        username="admin_ns",
        email="admin_ns@escola.example",
        password="pass",
        role="platform_admin",
    )
    client = APIClient()
    client.force_authenticate(admin_user)

    for path in (
        "/api/admin/super-directors/",
        "/api/admin/school-years/",
        "/api/admin/super-directors/grant/",
        "/api/admin/super-directors/invite/",
    ):
        resp = client.get(path)
        assert resp.status_code == status.HTTP_404_NOT_FOUND, f"{path} should be removed"


@pytest.mark.django_db
def test_django_admin_site_remains_at_admin_path():
    client = APIClient()
    resp = client.get("/admin/", follow=False)
    # Anonymous hit is redirected by Django admin to its login screen.
    assert resp.status_code in (status.HTTP_301_MOVED_PERMANENTLY, status.HTTP_302_FOUND)
    assert "/admin/login/" in resp.headers.get("Location", "")
