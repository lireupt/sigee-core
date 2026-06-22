from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.utils import timezone

from users.models import Notification, User
from users.services.notification_cleanup import cleanup_notifications, cleanup_read_notifications


def _user(username):
    return User.objects.create_user(username=username, email=f"{username}@escola.example", role="director", password="pass")


def _notification(recipient, *, is_read=True, age_days=0, deleted_age_days=None):
    note = Notification.objects.create(
        recipient=recipient,
        type="sample",
        title="Test",
        message="msg",
        is_read=is_read,
    )
    if age_days:
        Notification.objects.filter(pk=note.pk).update(updated_at=timezone.now() - timedelta(days=age_days))
    if deleted_age_days is not None:
        Notification.objects.filter(pk=note.pk).update(deleted_at=timezone.now() - timedelta(days=deleted_age_days))
    return note


@pytest.mark.django_db
def test_cleanup_deletes_old_read_notifications():
    user = _user("u_cleanup")
    _notification(user, is_read=True, age_days=100)
    _notification(user, is_read=True, age_days=50)
    _notification(user, is_read=False, age_days=200)

    result = cleanup_notifications(retention_days=90)

    assert result["deleted"] == 1
    assert Notification.objects.filter(recipient=user).count() == 2
    assert Notification.objects.filter(recipient=user, is_read=False).count() == 1


@pytest.mark.django_db
def test_cleanup_never_deletes_unread_notifications():
    user = _user("u_unread")
    _notification(user, is_read=False, age_days=365)

    result = cleanup_notifications(retention_days=30)

    assert result["deleted"] == 0
    assert Notification.objects.filter(recipient=user).count() == 1


@pytest.mark.django_db
def test_cleanup_command_reports_deleted_count():
    user = _user("u_cmd")
    _notification(user, is_read=True, age_days=100)

    out = StringIO()
    call_command("cleanup_notifications", "--days=90", stdout=out)

    assert "deleted=1" in out.getvalue()
    assert Notification.objects.filter(recipient=user).count() == 0


@pytest.mark.django_db
def test_cleanup_command_dry_run_does_not_delete():
    user = _user("u_dry")
    _notification(user, is_read=True, age_days=100)

    out = StringIO()
    call_command("cleanup_notifications", "--days=90", "--dry-run", stdout=out)

    assert "would_delete=1" in out.getvalue()
    assert Notification.objects.filter(recipient=user).count() == 1


@pytest.mark.django_db
def test_cleanup_purges_old_soft_deleted_notifications():
    user = _user("u_deleted_old")
    old_deleted = _notification(user, is_read=False, deleted_age_days=100)
    recent_deleted = _notification(user, is_read=False, deleted_age_days=10)
    active_old = _notification(user, is_read=False, age_days=200)

    result = cleanup_notifications(retention_days=90, deleted_retention_days=90)

    assert result["soft_deleted_purged"] == 1
    assert not Notification.objects.filter(pk=old_deleted.pk).exists()
    assert Notification.objects.filter(pk=recent_deleted.pk).exists()
    assert Notification.objects.filter(pk=active_old.pk).exists()


@pytest.mark.django_db
def test_deleted_retention_does_not_purge_non_deleted_notifications():
    user = _user("u_deleted_active")
    active_read = _notification(user, is_read=True, age_days=10)
    active_unread = _notification(user, is_read=False, age_days=365)

    result = cleanup_notifications(retention_days=90, deleted_retention_days=90)

    assert result["soft_deleted_purged"] == 0
    assert Notification.objects.filter(pk=active_read.pk).exists()
    assert Notification.objects.filter(pk=active_unread.pk).exists()


@pytest.mark.django_db
def test_cleanup_command_reports_soft_deleted_purge_count():
    user = _user("u_deleted_cmd")
    _notification(user, is_read=False, deleted_age_days=100)
    _notification(user, is_read=False, deleted_age_days=10)

    out = StringIO()
    call_command("cleanup_notifications", "--days=90", "--deleted-days=90", stdout=out)

    output = out.getvalue()
    assert "deleted=0" in output
    assert "soft_deleted_purged=1" in output
    assert "deleted_retention_days=90" in output
    assert Notification.objects.filter(recipient=user).count() == 1


@pytest.mark.django_db
def test_cleanup_read_notifications_wrapper_remains_supported():
    user = _user("u_wrapper")
    _notification(user, is_read=True, age_days=100)

    result = cleanup_read_notifications(retention_days=90)

    assert result["deleted"] == 1
    assert result["read_deleted"] == 1
    assert Notification.objects.filter(recipient=user).count() == 0


@pytest.mark.django_db
def test_cleanup_command_dry_run_reports_soft_deleted_without_deleting():
    user = _user("u_deleted_dry")
    _notification(user, is_read=False, deleted_age_days=100)

    out = StringIO()
    call_command("cleanup_notifications", "--deleted-days=90", "--dry-run", stdout=out)

    output = out.getvalue()
    assert "would_purge_soft_deleted=1" in output
    assert "deleted_retention_days=90" in output
    assert Notification.objects.filter(recipient=user).count() == 1
