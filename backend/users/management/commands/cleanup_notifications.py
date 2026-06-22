from django.core.management.base import BaseCommand

from users.services.notification_cleanup import (
    DEFAULT_RETENTION_DAYS,
    NOTIFICATION_DELETED_RETENTION_DAYS,
    cleanup_notifications,
)


class Command(BaseCommand):
    help = (
        "Delete read notifications older than a given number of days.\n\n"
        "Only removes notifications that are already marked as read, and purges "
        "old soft-deleted notifications. Unread active notifications are never deleted.\n\n"
        "Examples:\n"
        f"  python manage.py cleanup_notifications               # default read={DEFAULT_RETENTION_DAYS} days, deleted={NOTIFICATION_DELETED_RETENTION_DAYS} days\n"
        "  python manage.py cleanup_notifications --days 30    # more aggressive\n"
        "  python manage.py cleanup_notifications --dry-run    # preview without deleting"
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--days",
            type=int,
            default=DEFAULT_RETENTION_DAYS,
            help=f"Retain read notifications for this many days (default: {DEFAULT_RETENTION_DAYS}).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report how many would be deleted without actually deleting.",
        )
        parser.add_argument(
            "--deleted-days",
            type=int,
            default=NOTIFICATION_DELETED_RETENTION_DAYS,
            help=(
                "Permanently purge soft-deleted notifications after this many days "
                f"(default: {NOTIFICATION_DELETED_RETENTION_DAYS})."
            ),
        )

    def handle(self, *args, **options):
        days = options["days"]
        deleted_days = options["deleted_days"]
        dry_run = options["dry_run"]

        if dry_run:
            from users.models import Notification
            from django.utils import timezone
            from datetime import timedelta
            cutoff = timezone.now() - timedelta(days=days)
            deleted_cutoff = timezone.now() - timedelta(days=deleted_days)
            read_count = Notification.objects.filter(is_read=True, updated_at__lt=cutoff).count()
            soft_deleted_count = Notification.objects.filter(
                deleted_at__isnull=False,
                deleted_at__lt=deleted_cutoff,
            ).count()
            self.stdout.write(f"would_delete={read_count}")
            self.stdout.write(f"would_purge_soft_deleted={soft_deleted_count}")
            self.stdout.write(f"retention_days={days}")
            self.stdout.write(f"deleted_retention_days={deleted_days}")
            self.stdout.write(self.style.WARNING("Dry run — nothing deleted."))
            return

        result = cleanup_notifications(retention_days=days, deleted_retention_days=deleted_days)
        self.stdout.write(f"deleted={result['deleted']}")
        self.stdout.write(f"soft_deleted_purged={result['soft_deleted_purged']}")
        self.stdout.write(f"retention_days={result['retention_days']}")
        self.stdout.write(f"deleted_retention_days={result['deleted_retention_days']}")
        self.stdout.write(self.style.SUCCESS("Notification cleanup complete."))
