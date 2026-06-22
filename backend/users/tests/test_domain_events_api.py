from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from users.models import Course, DomainEvent, SchoolYear, User


def _mk_user(username: str, email: str, role: str) -> User:
    return User.objects.create_user(username=username, email=email, password="pass", role=role)


@pytest.mark.django_db
def test_platform_admin_can_list_domain_events():
    actor = _mk_user("pa_actor", "pa_actor@escola.example", "platform_admin")
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=timezone.now().date(),
        ends_on=timezone.now().date() + timedelta(days=300),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Tecnologias", code="TGPSI")
    event = DomainEvent.objects.create(
        event_type="platform_admin_granted",
        actor=actor,
        scope_school_year=school_year,
        scope_course=course,
        entity_type="User",
        entity_id="15",
        metadata={"target_user_id": 15},
    )

    client = APIClient()
    client.force_authenticate(actor)
    resp = client.get("/api/domain-events/")

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["count"] >= 1
    row = next(item for item in resp.data["results"] if item["id"] == event.id)
    assert row["event_type"] == "platform_admin_granted"
    assert row["actor"] == actor.id
    assert row["actor_email"] == actor.email
    assert row["actor_name"] is None
    assert row["scope_school_year"] == school_year.id
    assert row["scope_school_year_label"] == "2025/2026"
    assert row["scope_course"] == course.id
    assert row["scope_course_label"] == "TGPSI"
    assert row["metadata"]["target_user_id"] == 15


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["super_director", "director", "student"])
def test_non_platform_roles_forbidden_from_domain_events(role):
    actor = _mk_user(f"user_{role}", f"user_{role}@escola.example", role)
    DomainEvent.objects.create(event_type="sample_event", entity_type="Test", entity_id="1", metadata={})

    client = APIClient()
    client.force_authenticate(actor)
    resp = client.get("/api/domain-events/")
    assert resp.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_domain_events_filters_and_search():
    platform_admin = _mk_user("pa_filter", "pa_filter@escola.example", "platform_admin")
    actor = _mk_user("actor_filter", "actor_filter@escola.example", "director")
    school_year = SchoolYear.objects.create(
        code="2024/2025",
        starts_on=timezone.now().date() - timedelta(days=400),
        ends_on=timezone.now().date() - timedelta(days=40),
        status=SchoolYear.STATUS_CLOSED,
    )
    course = Course.objects.create(name="Electrónica", code="ELEC")

    match = DomainEvent.objects.create(
        event_type="timesheet_submitted",
        actor=actor,
        scope_school_year=school_year,
        scope_course=course,
        entity_type="TimesheetEntry",
        entity_id="101",
        metadata={"from_status": "draft", "to_status": "submitted"},
    )
    DomainEvent.objects.create(
        event_type="proposal_created",
        actor=platform_admin,
        entity_type="InternshipAssignment",
        entity_id="102",
        metadata={"status": "proposed"},
    )

    client = APIClient()
    client.force_authenticate(platform_admin)

    resp = client.get(
        "/api/domain-events/",
        {
            "event_type": "timesheet",
            "actor": actor.email,
            "entity_type": "Timesheet",
            "school_year": "2024/2025",
            "course": "ELEC",
            "search": "101",
        },
    )
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["count"] == 1
    assert resp.data["results"][0]["id"] == match.id


@pytest.mark.django_db
def test_domain_events_pagination_and_default_ordering_desc():
    platform_admin = _mk_user("pa_pagination", "pa_pagination@escola.example", "platform_admin")
    e1 = DomainEvent.objects.create(event_type="e1", entity_type="X", entity_id="1", metadata={})
    e2 = DomainEvent.objects.create(event_type="e2", entity_type="X", entity_id="2", metadata={})
    e3 = DomainEvent.objects.create(event_type="e3", entity_type="X", entity_id="3", metadata={})

    now = timezone.now()
    DomainEvent.objects.filter(pk=e1.pk).update(occurred_at=now - timedelta(days=2))
    DomainEvent.objects.filter(pk=e2.pk).update(occurred_at=now - timedelta(days=1))
    DomainEvent.objects.filter(pk=e3.pk).update(occurred_at=now)

    client = APIClient()
    client.force_authenticate(platform_admin)
    resp = client.get("/api/domain-events/", {"page_size": 2})

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["count"] == 3
    assert len(resp.data["results"]) == 2
    assert resp.data["next"] is not None
    returned_ids = [item["id"] for item in resp.data["results"]]
    assert returned_ids == [e3.id, e2.id]
