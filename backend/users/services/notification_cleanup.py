from __future__ import annotations

from django.utils import timezone
from datetime import timedelta

from users.models import Notification


DEFAULT_RETENTION_DAYS = 90
NOTIFICATION_DELETED_RETENTION_DAYS = 90


def cleanup_notifications(
    *,
    retention_days: int = DEFAULT_RETENTION_DAYS,
    deleted_retention_days: int = NOTIFICATION_DELETED_RETENTION_DAYS,
) -> dict:
    cutoff = timezone.now() - timedelta(days=retention_days)
    read_qs = Notification.objects.filter(is_read=True, updated_at__lt=cutoff)
    read_deleted = read_qs.count()
    read_qs.delete()

    deleted_cutoff = timezone.now() - timedelta(days=deleted_retention_days)
    soft_deleted_qs = Notification.objects.filter(
        deleted_at__isnull=False,
        deleted_at__lt=deleted_cutoff,
    )
    soft_deleted_purged = soft_deleted_qs.count()
    soft_deleted_qs.delete()

    return {
        "deleted": read_deleted,
        "read_deleted": read_deleted,
        "soft_deleted_purged": soft_deleted_purged,
        "retention_days": retention_days,
        "deleted_retention_days": deleted_retention_days,
        "cutoff": cutoff,
        "deleted_cutoff": deleted_cutoff,
    }


def cleanup_read_notifications(
    *,
    retention_days: int = DEFAULT_RETENTION_DAYS,
    deleted_retention_days: int = NOTIFICATION_DELETED_RETENTION_DAYS,
) -> dict:
    return cleanup_notifications(
        retention_days=retention_days,
        deleted_retention_days=deleted_retention_days,
    )
