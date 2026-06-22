import pytest
from django.utils import timezone

from users.models import Notification, User
from users.services.notifications import create_notifications, mark_unread_notifications_read


@pytest.mark.django_db
def test_create_notifications_dedupe_unread_same_recipient_type_link():
    user = User.objects.create_user(username="dedupe_user", email="dedupe@example.com", role="student", password="pass")

    first = create_notifications(
        recipients=[user],
        notification_type="sample_pending",
        title="Initial",
        message="Initial message",
        link="/student/daily-log",
        send_email=False,
        dedupe_unread=True,
    )
    second = create_notifications(
        recipients=[user],
        notification_type="sample_pending",
        title="Updated",
        message="Updated message",
        link="/student/daily-log",
        send_email=False,
        dedupe_unread=True,
    )

    assert len(first) == 1
    assert second == []
    assert Notification.objects.filter(recipient=user, type="sample_pending", link="/student/daily-log").count() == 1
    note = Notification.objects.get(recipient=user, type="sample_pending", link="/student/daily-log")
    assert note.title == "Updated"
    assert note.message == "Updated message"


@pytest.mark.django_db
def test_create_notifications_dedupe_ignores_read_notifications():
    user = User.objects.create_user(username="dedupe_read", email="dedupe_read@example.com", role="student", password="pass")
    Notification.objects.create(
        recipient=user,
        type="sample_pending",
        title="Read",
        message="Read",
        link="/student/daily-log",
        is_read=True,
    )

    created = create_notifications(
        recipients=[user],
        notification_type="sample_pending",
        title="Unread",
        message="Unread",
        link="/student/daily-log",
        send_email=False,
        dedupe_unread=True,
    )

    assert len(created) == 1
    assert Notification.objects.filter(recipient=user, type="sample_pending", link="/student/daily-log").count() == 2


@pytest.mark.django_db
def test_create_notifications_dedupe_ignores_deleted_notifications():
    user = User.objects.create_user(username="dedupe_deleted", email="dedupe_deleted@example.com", role="student", password="pass")
    Notification.objects.create(
        recipient=user,
        type="sample_pending",
        title="Deleted",
        message="Deleted",
        link="/student/daily-log",
        deleted_at=timezone.now(),
    )

    created = create_notifications(
        recipients=[user],
        notification_type="sample_pending",
        title="Unread",
        message="Unread",
        link="/student/daily-log",
        send_email=False,
        dedupe_unread=True,
    )

    assert len(created) == 1
    assert Notification.objects.filter(recipient=user, type="sample_pending", link="/student/daily-log").count() == 2


@pytest.mark.django_db
def test_create_notifications_dedupe_allows_different_link_and_recipient():
    user = User.objects.create_user(username="dedupe_a", email="dedupe_a@example.com", role="student", password="pass")
    other = User.objects.create_user(username="dedupe_b", email="dedupe_b@example.com", role="student", password="pass")
    Notification.objects.create(
        recipient=user,
        type="sample_pending",
        title="Existing",
        message="Existing",
        link="/student/daily-log",
    )

    created = create_notifications(
        recipients=[user, other],
        notification_type="sample_pending",
        title="New",
        message="New",
        link="/student/assignments",
        send_email=False,
        dedupe_unread=True,
    )
    created += create_notifications(
        recipients=[other],
        notification_type="sample_pending",
        title="Other",
        message="Other",
        link="/student/daily-log",
        send_email=False,
        dedupe_unread=True,
    )

    assert len(created) == 3
    assert Notification.objects.filter(type="sample_pending").count() == 4


@pytest.mark.django_db
def test_mark_unread_notifications_read_marks_only_matching_unread_notifications():
    user = User.objects.create_user(username="cleanup_a", email="cleanup_a@example.com", role="student", password="pass")
    other = User.objects.create_user(username="cleanup_b", email="cleanup_b@example.com", role="student", password="pass")
    matching = Notification.objects.create(
        recipient=user,
        type="sample_pending",
        title="Match",
        message="Match",
        link="/student/daily-log",
    )
    other_type = Notification.objects.create(
        recipient=user,
        type="other_pending",
        title="Other type",
        message="Other type",
        link="/student/daily-log",
    )
    other_link = Notification.objects.create(
        recipient=user,
        type="sample_pending",
        title="Other link",
        message="Other link",
        link="/student/assignments",
    )
    foreign = Notification.objects.create(
        recipient=other,
        type="sample_pending",
        title="Foreign",
        message="Foreign",
        link="/student/daily-log",
    )
    read = Notification.objects.create(
        recipient=user,
        type="sample_pending",
        title="Read",
        message="Read",
        link="/student/daily-log",
        is_read=True,
    )

    updated = mark_unread_notifications_read(
        recipients=[user],
        notification_type="sample_pending",
        link="/student/daily-log",
    )

    assert updated == 1
    for note in [matching, other_type, other_link, foreign, read]:
        note.refresh_from_db()
    assert matching.is_read is True
    assert matching.read_at is not None
    assert other_type.is_read is False
    assert other_link.is_read is False
    assert foreign.is_read is False
    assert read.is_read is True


@pytest.mark.django_db
def test_create_notifications_stores_metadata_and_dedupes_by_identity_fields():
    user = User.objects.create_user(username="dedupe_meta", email="dedupe_meta@example.com", role="student", password="pass")

    first = create_notifications(
        recipients=[user],
        notification_type="daily_log_rejected",
        title="Initial",
        message="Initial message",
        link="/student/daily-log",
        send_email=False,
        dedupe_unread=True,
        metadata={"assignment_id": 1, "daily_log_id": 2, "entry_id": 3, "attempt": 1},
        dedupe_key_fields=("assignment_id", "daily_log_id", "entry_id"),
    )
    second = create_notifications(
        recipients=[user],
        notification_type="daily_log_rejected",
        title="Updated",
        message="Updated message",
        link="/student/daily-log",
        send_email=False,
        dedupe_unread=True,
        metadata={"assignment_id": 1, "daily_log_id": 2, "entry_id": 3, "attempt": 2},
        dedupe_key_fields=("assignment_id", "daily_log_id", "entry_id"),
    )

    assert len(first) == 1
    assert second == []
    note = Notification.objects.get(recipient=user, type="daily_log_rejected")
    assert note.metadata == {"assignment_id": 1, "daily_log_id": 2, "entry_id": 3, "attempt": 2}
    assert note.title == "Updated"


@pytest.mark.django_db
def test_create_notifications_allows_same_link_with_different_metadata_identity():
    user = User.objects.create_user(username="dedupe_meta_diff", email="dedupe_meta_diff@example.com", role="student", password="pass")

    for entry_id in [3, 4]:
        create_notifications(
            recipients=[user],
            notification_type="daily_log_rejected",
            title=f"Entry {entry_id}",
            message="Needs changes",
            link="/student/daily-log",
            send_email=False,
            dedupe_unread=True,
            metadata={"assignment_id": 1, "daily_log_id": 2, "entry_id": entry_id},
            dedupe_key_fields=("assignment_id", "daily_log_id", "entry_id"),
        )

    assert Notification.objects.filter(recipient=user, type="daily_log_rejected", link="/student/daily-log").count() == 2


@pytest.mark.django_db
def test_mark_unread_notifications_read_filters_by_metadata_subset():
    user = User.objects.create_user(username="cleanup_meta", email="cleanup_meta@example.com", role="student", password="pass")
    matching = Notification.objects.create(
        recipient=user,
        type="daily_log_rejected",
        title="Match",
        message="Match",
        link="/student/daily-log",
        metadata={"assignment_id": 1, "daily_log_id": 2, "entry_id": 3},
    )
    other_entry = Notification.objects.create(
        recipient=user,
        type="daily_log_rejected",
        title="Other",
        message="Other",
        link="/student/daily-log",
        metadata={"assignment_id": 1, "daily_log_id": 2, "entry_id": 4},
    )

    updated = mark_unread_notifications_read(
        recipients=[user],
        notification_type="daily_log_rejected",
        link="/student/daily-log",
        metadata={"assignment_id": 1, "entry_id": 3},
    )

    assert updated == 1
    matching.refresh_from_db()
    other_entry.refresh_from_db()
    assert matching.is_read is True
    assert other_entry.is_read is False
