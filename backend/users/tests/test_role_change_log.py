import pytest

from users.auth_utils import update_user_role
from users.models import RoleChangeLog, User


@pytest.mark.django_db
def test_update_user_role_creates_log():
    user = User.objects.create_user(username="roleuser", password="pass", role="company", email="r@e.com")
    admin = User.objects.create_user(username="admin1", password="pass", role="super_director", email="admin@example.com")

    update_user_role(user, "director", changed_by=admin)

    logs = RoleChangeLog.objects.filter(user=user)
    assert logs.count() == 1
    log = logs.first()
    assert log.old_role == "company"
    assert log.new_role == "director"
    assert log.changed_by == admin


@pytest.mark.django_db
def test_update_user_role_no_log_when_same():
    user = User.objects.create_user(username="sameuser", password="pass", role="student", email="s@example.com")

    update_user_role(user, "student")

    assert RoleChangeLog.objects.filter(user=user).count() == 0


@pytest.mark.django_db
def test_update_user_role_accepts_actor_alias():
    user = User.objects.create_user(username="actoruser", password="pass", role="company", email="a@e.com")
    admin = User.objects.create_user(username="admin2", password="pass", role="super_director", email="admin2@example.com")

    update_user_role(user, "director", actor=admin)

    log = RoleChangeLog.objects.get(user=user)
    assert log.old_role == "company"
    assert log.new_role == "director"
    assert log.changed_by == admin
