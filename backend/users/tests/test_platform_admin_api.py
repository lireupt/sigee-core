from unittest.mock import patch

import pytest
from django.test import override_settings
from rest_framework import status
from rest_framework.settings import api_settings
from rest_framework.test import APIClient
from rest_framework.throttling import ScopedRateThrottle

from users.models import DomainEvent, DirectorProfile, Invitation, User


@pytest.fixture(autouse=True)
def escola_school_domain(monkeypatch):
    """Pin school-domain config to escola.example for this module."""
    monkeypatch.setenv("SIGEE_SCHOOL_EMAIL_DOMAIN", "escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_TEMPLATE", "a{process_number}@escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_REGEX", r"^a(?P<process_number>\d+)@escola.example$")
    monkeypatch.setenv("SIGEE_DIRECTOR_EMAIL_REGEX", r"^[a-z]+(?:\.[a-z]+)+@escola.example$")
    monkeypatch.setenv("SIGEE_TECHNICIAN_EMAIL_REGEX", r"^[a-z]+(?:-[a-z]+)+@escola.example$")
    monkeypatch.delenv("AUTH_ALLOWED_EMAIL_DOMAINS", raising=False)


def _mk_user(username: str, email: str, role: str = "director") -> User:
    return User.objects.create_user(username=username, email=email, password="pass", role=role)


@pytest.mark.django_db
def test_platform_admin_can_grant_user():
    actor = _mk_user("pa_actor", "pa_actor@escola.example", role="platform_admin")
    target = _mk_user("target_u", "target_u@escola.example", role="director")
    client = APIClient()
    client.force_authenticate(actor)

    resp = client.post("/api/admins/grant/", {"user_id": target.id, "confirm": "CONFIRMAR"}, format="json")
    assert resp.status_code == status.HTTP_200_OK
    target.refresh_from_db()
    assert target.role == "platform_admin"

    event = DomainEvent.objects.filter(event_type="platform_admin_granted").order_by("-occurred_at").first()
    assert event is not None
    assert event.actor_id == actor.id
    assert event.entity_type == "User"
    assert event.entity_id == str(target.id)
    assert event.metadata.get("target_user_id") == target.id


@pytest.mark.django_db
def test_platform_admin_list_returns_only_platform_admin_users():
    actor = _mk_user("pa_list", "pa_list@escola.example", role="platform_admin")
    _mk_user("pa_list_2", "pa_list_2@escola.example", role="platform_admin")
    _mk_user("dir_list", "dir_list@escola.example", role="director")
    client = APIClient()
    client.force_authenticate(actor)

    resp = client.get("/api/admins/")
    assert resp.status_code == status.HTTP_200_OK
    assert isinstance(resp.data, list)
    assert all(row.get("role") == "platform_admin" for row in resp.data)


@pytest.mark.django_db
def test_non_admin_cannot_grant_platform_admin():
    actor = _mk_user("director_actor", "director_actor@escola.example", role="director")
    target = _mk_user("target2", "target2@escola.example", role="director")
    client = APIClient()
    client.force_authenticate(actor)

    resp = client.post("/api/admins/grant/", {"user_id": target.id, "confirm": "CONFIRMAR"}, format="json")
    assert resp.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_super_director_forbidden_from_listing_platform_admins():
    actor = _mk_user("sd_actor_list", "sd_actor_list@escola.example", role="super_director")
    _mk_user("pa_visible", "pa_visible@escola.example", role="platform_admin")
    client = APIClient()
    client.force_authenticate(actor)

    resp = client.get("/api/admins/")
    assert resp.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_super_director_forbidden_from_granting_platform_admin():
    actor = _mk_user("sd_actor_grant", "sd_actor_grant@escola.example", role="super_director")
    target = _mk_user("sd_target_grant", "sd_target_grant@escola.example", role="director")
    client = APIClient()
    client.force_authenticate(actor)

    resp = client.post("/api/admins/grant/", {"user_id": target.id, "confirm": "CONFIRMAR"}, format="json")
    assert resp.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_super_director_forbidden_from_revoking_platform_admin():
    actor = _mk_user("sd_actor_revoke", "sd_actor_revoke@escola.example", role="super_director")
    target = _mk_user("sd_target_revoke", "sd_target_revoke@escola.example", role="platform_admin")
    client = APIClient()
    client.force_authenticate(actor)

    resp = client.post("/api/admins/revoke/", {"user_id": target.id, "confirm": "CONFIRMAR"}, format="json")
    assert resp.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_superuser_without_platform_admin_role_forbidden_from_admin_management():
    actor = User.objects.create_superuser(
        username="sys_admin_only",
        email="sys_admin_only@escola.example",
        password="pass",
    )
    actor.role = "director"
    actor.save(update_fields=["role"])
    target = _mk_user("target3", "target3@escola.example", role="director")
    client = APIClient()
    client.force_authenticate(actor)

    assert client.get("/api/admins/").status_code == status.HTTP_403_FORBIDDEN
    assert (
        client.post("/api/admins/grant/", {"user_id": target.id, "confirm": "CONFIRMAR"}, format="json").status_code
        == status.HTTP_403_FORBIDDEN
    )


@pytest.mark.django_db
def test_revoke_last_platform_admin_returns_conflict():
    only_admin = _mk_user("only_admin", "only_admin@escola.example", role="platform_admin")
    client = APIClient()
    client.force_authenticate(only_admin)

    resp = client.post("/api/admins/revoke/", {"user_id": only_admin.id, "confirm": "CONFIRMAR"}, format="json")
    assert resp.status_code == status.HTTP_409_CONFLICT
    only_admin.refresh_from_db()
    assert only_admin.role == "platform_admin"


@pytest.mark.django_db
def test_revoke_platform_admin_when_multiple_exists():
    actor = _mk_user("admin_a", "admin_a@escola.example", role="platform_admin")
    target = _mk_user("admin_b", "admin_b@escola.example", role="platform_admin")
    client = APIClient()
    client.force_authenticate(actor)

    resp = client.post("/api/admins/revoke/", {"user_id": target.id, "confirm": "CONFIRMAR"}, format="json")
    assert resp.status_code == status.HTTP_200_OK
    target.refresh_from_db()
    assert target.role == "director"

    event = DomainEvent.objects.filter(event_type="platform_admin_revoked").order_by("-occurred_at").first()
    assert event is not None
    assert event.actor_id == actor.id
    assert event.entity_type == "User"
    assert event.entity_id == str(target.id)
    assert event.metadata.get("target_user_id") == target.id


@pytest.mark.django_db
def test_grant_requires_confirm_string():
    actor = _mk_user("pa_confirm", "pa_confirm@escola.example", role="platform_admin")
    target = _mk_user("target_confirm", "target_confirm@escola.example", role="director")
    client = APIClient()
    client.force_authenticate(actor)

    resp = client.post("/api/admins/grant/", {"user_id": target.id, "confirm": "WRONG"}, format="json")
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    target.refresh_from_db()
    assert target.role == "director"


@pytest.mark.django_db
@patch("core.audit.logger")
def test_admin_role_change_throttle_returns_429(_audit_logger, throttle_cache, settings):
    actor = _mk_user("pa_thr", "pa_thr@escola.example", role="platform_admin")
    t1 = _mk_user("t1", "t1@escola.example", role="director")
    t2 = _mk_user("t2", "t2@escola.example", role="director")
    t3 = _mk_user("t3", "t3@escola.example", role="director")

    client = APIClient()
    client.force_authenticate(actor)

    rest_conf = settings.REST_FRAMEWORK.copy()
    rest_conf["DEFAULT_THROTTLE_CLASSES"] = [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ]
    throttle_rates = rest_conf.get("DEFAULT_THROTTLE_RATES", {}).copy()
    throttle_rates["anon"] = "100/hour"
    throttle_rates["admin_role_change"] = "2/minute"
    rest_conf["DEFAULT_THROTTLE_RATES"] = throttle_rates

    with override_settings(REST_FRAMEWORK=rest_conf, DISABLE_THROTTLING=False):
        api_settings.reload()
        previous_rates = ScopedRateThrottle.THROTTLE_RATES
        ScopedRateThrottle.THROTTLE_RATES = rest_conf["DEFAULT_THROTTLE_RATES"]
        try:
            r1 = client.post("/api/admins/grant/", {"user_id": t1.id, "confirm": "CONFIRMAR"}, format="json")
            r2 = client.post("/api/admins/grant/", {"user_id": t2.id, "confirm": "CONFIRMAR"}, format="json")
            r3 = client.post("/api/admins/grant/", {"user_id": t3.id, "confirm": "CONFIRMAR"}, format="json")
        finally:
            ScopedRateThrottle.THROTTLE_RATES = previous_rates
            api_settings.reload()

    assert r1.status_code == status.HTTP_200_OK
    assert r2.status_code == status.HTTP_200_OK
    assert r3.status_code == status.HTTP_429_TOO_MANY_REQUESTS


@pytest.mark.django_db
def test_platform_admin_can_search_users():
    actor = _mk_user("search_pa", "search_pa@escola.example", role="platform_admin")
    _mk_user("alice_one", "alice.one@escola.example", role="director")
    _mk_user("bob_user", "bob.user@escola.example", role="student")
    client = APIClient()
    client.force_authenticate(actor)

    resp = client.get("/api/users/search/?q=alice")
    assert resp.status_code == status.HTTP_200_OK
    assert isinstance(resp.data, list)
    assert any(row.get("email") == "alice.one@escola.example" for row in resp.data)


@pytest.mark.django_db
def test_non_admin_forbidden_to_search_users():
    actor = _mk_user("search_dir", "search_dir@escola.example", role="director")
    _mk_user("alice_two", "alice.two@escola.example", role="student")
    client = APIClient()
    client.force_authenticate(actor)

    resp = client.get("/api/users/search/?q=alice")
    assert resp.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_platform_admin_can_list_super_directors_and_pending_invites():
    actor = _mk_user("pa_sd_list", "pa_sd_list@escola.example", role="platform_admin")
    super_dc = _mk_user("super_list", "super.list@escola.example", role="super_director")
    Invitation.objects.create(
        email="novo.super@escola.example",
        role="super_director",
        target_role="super_director",
        created_by=actor,
    )
    client = APIClient()
    client.force_authenticate(actor)

    resp = client.get("/api/administrator/super-directors/")
    assert resp.status_code == status.HTTP_200_OK
    assert any(row.get("email") == super_dc.email for row in resp.data["users"])
    assert any(row.get("email") == "novo.super@escola.example" for row in resp.data["pending_invites"])


@pytest.mark.django_db
def test_platform_admin_can_grant_super_director():
    actor = _mk_user("pa_sd_grant", "pa_sd_grant@escola.example", role="platform_admin")
    target = _mk_user("dir_sd_target", "dir_sd_target@escola.example", role="director")
    client = APIClient()
    client.force_authenticate(actor)

    resp = client.post(
        "/api/administrator/super-directors/grant/",
        {"user_id": target.id, "confirm": "CONFIRMAR"},
        format="json",
    )
    assert resp.status_code == status.HTTP_200_OK
    target.refresh_from_db()
    assert target.role == "super_director"
    assert DirectorProfile.objects.filter(user=target).exists()

    event = DomainEvent.objects.filter(event_type="super_director_granted").order_by("-occurred_at").first()
    assert event is not None
    assert event.actor_id == actor.id
    assert event.entity_id == str(target.id)

    promoted_event = DomainEvent.objects.filter(event_type="super_director_promoted").order_by("-occurred_at").first()
    assert promoted_event is not None
    assert promoted_event.actor_id == actor.id
    assert promoted_event.entity_id == str(target.id)


@pytest.mark.django_db
def test_platform_admin_can_promote_super_director_via_alias_endpoint():
    actor = _mk_user("pa_sd_promote_alias", "pa_sd_promote_alias@escola.example", role="platform_admin")
    target = _mk_user("dir_sd_target_alias", "dir_sd_target_alias@escola.example", role="director")
    client = APIClient()
    client.force_authenticate(actor)

    resp = client.post(
        "/api/administrator/promote/super-director/",
        {"user_id": target.id, "confirm": "CONFIRMAR"},
        format="json",
    )
    assert resp.status_code == status.HTTP_200_OK
    target.refresh_from_db()
    assert target.role == "super_director"


@pytest.mark.django_db
def test_platform_admin_can_invite_super_director():
    actor = _mk_user("pa_sd_invite", "pa_sd_invite@escola.example", role="platform_admin")
    client = APIClient()
    client.force_authenticate(actor)

    resp = client.post(
        "/api/administrator/super-directors/invite/",
        {"email": "novo.super.dc@escola.example"},
        format="json",
    )
    assert resp.status_code == status.HTTP_201_CREATED
    invite = Invitation.objects.get(email="novo.super.dc@escola.example")
    assert invite.target_role == "super_director"
    assert invite.created_by_id == actor.id

    event = DomainEvent.objects.filter(event_type="super_director_invited").order_by("-occurred_at").first()
    assert event is not None
    assert event.actor_id == actor.id
    assert event.entity_id == str(invite.id)


@pytest.mark.django_db
def test_platform_admin_can_invite_super_director_via_alias_endpoint():
    actor = _mk_user("pa_sd_invite_alias", "pa_sd_invite_alias@escola.example", role="platform_admin")
    client = APIClient()
    client.force_authenticate(actor)

    resp = client.post(
        "/api/administrator/invites/super-director/",
        {"email": "super.alias@escola.example"},
        format="json",
    )
    assert resp.status_code == status.HTTP_201_CREATED
    assert Invitation.objects.filter(email="super.alias@escola.example", target_role="super_director").exists()


@pytest.mark.django_db
def test_platform_admin_super_director_invite_requires_director_email_pattern():
    actor = _mk_user("pa_sd_bad", "pa_sd_bad@escola.example", role="platform_admin")
    client = APIClient()
    client.force_authenticate(actor)

    resp = client.post(
        "/api/administrator/super-directors/invite/",
        {"email": "nome-apelido@escola.example"},
        format="json",
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_non_admin_forbidden_from_super_director_management_endpoints():
    actor = _mk_user("dir_sd_forbid", "dir_sd_forbid@escola.example", role="director")
    target = _mk_user("dir_sd_target2", "dir_sd_target2@escola.example", role="director")
    client = APIClient()
    client.force_authenticate(actor)

    assert client.get("/api/administrator/super-directors/").status_code == status.HTTP_403_FORBIDDEN
    assert (
        client.post(
            "/api/administrator/super-directors/grant/",
            {"user_id": target.id, "confirm": "CONFIRMAR"},
            format="json",
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )
    assert (
        client.post(
            "/api/administrator/super-directors/invite/",
            {"email": "novo.super.dc@escola.example"},
            format="json",
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )
