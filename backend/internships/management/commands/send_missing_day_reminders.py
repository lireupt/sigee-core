from django.core.management.base import BaseCommand
from django.utils import timezone

from internships.services.missing_day_notification_policy import apply_missing_day_notification_policy_batch


class Command(BaseCommand):
    help = (
        "Process in-app reminders for internship daily logs with missing expected days.\n\n"
        "Example:\n"
        "  python manage.py send_missing_day_reminders"
    )

    def handle(self, *args, **options):
        summary = apply_missing_day_notification_policy_batch(today=timezone.localdate())
        self.stdout.write(f"checked={summary['checked']}")
        self.stdout.write(f"student_reminders_sent={summary['student_reminders_sent']}")
        self.stdout.write(f"director_notifications_sent={summary['director_notifications_sent']}")
        self.stdout.write(f"skipped_by_cadence={summary['skipped_by_cadence']}")
        self.stdout.write(self.style.SUCCESS("Missing day reminders processed."))
