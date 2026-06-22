import logging
import uuid

import pytest
from rest_framework import status
from rest_framework.test import APIClient
from django.test import override_settings

from users.models import User, Course, SchoolYear


@pytest.mark.django_db
@override_settings(LEGACY_INVITES_ENABLED=True, FRONTEND_BASE_URL="http://localhost:5173")
def test_token_prefix_not_logged_in_production(settings, caplog):
    settings.DEBUG = False
    SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-07-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    user = User.objects.create_superuser(
        username="admin",
        email="admin@example.com",
        password="pass1234",
    )
    course = Course.objects.create(name="TIS", code="TIS")
    client = APIClient()
    client.force_authenticate(user)
    payload = {"email": f"invite_{uuid.uuid4().hex[:6]}@example.com", "courses": [course.id]}

    with caplog.at_level(logging.INFO):
        resp = client.post("/api/invitations/company/", payload, format="json")

    assert resp.status_code == status.HTTP_201_CREATED
    invite_logs = [record for record in caplog.records if record.msg == "invitation_created"]
    assert invite_logs
    assert all("token_prefix" not in record.__dict__ for record in invite_logs)
