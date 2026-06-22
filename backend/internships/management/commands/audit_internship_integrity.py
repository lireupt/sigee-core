from django.core.management.base import BaseCommand
from django.db.models import F, Q

from internships.models import (
    InternshipAssignment,
    InternshipDailyLog,
    InternshipDailyLogEntry,
    InternshipExpectedLogDay,
)


class Command(BaseCommand):
    help = (
        "Read-only audit for internship tracking integrity.\n\n"
        "Reports missing daily logs, mismatched daily-log entries, invalid "
        "assignment relations, and detectable expected-day anomalies."
    )

    def handle(self, *args, **options):
        accepted_without_daily_log = InternshipAssignment.objects.filter(
            status=InternshipAssignment.STATUS_ACCEPTED,
            daily_log__isnull=True,
        )
        entries_with_assignment_mismatch = InternshipDailyLogEntry.objects.exclude(
            assignment_id=F("daily_log__assignment_id")
        )
        assignments_without_enrollment = InternshipAssignment.objects.filter(enrollment__isnull=True)
        daily_logs_without_assignment = InternshipDailyLog.objects.filter(assignment__isnull=True)
        expected_days_without_daily_log = InternshipExpectedLogDay.objects.filter(
            assignment__status=InternshipAssignment.STATUS_ACCEPTED,
            assignment__daily_log__isnull=False,
            daily_log__isnull=True,
        )
        expected_days_with_wrong_daily_log = InternshipExpectedLogDay.objects.exclude(
            Q(daily_log__isnull=True) | Q(daily_log_id=F("assignment__daily_log__id"))
        )
        expected_days_with_status_but_no_entry = InternshipExpectedLogDay.objects.filter(
            status__in=[
                InternshipExpectedLogDay.STATUS_SUBMITTED,
                InternshipExpectedLogDay.STATUS_APPROVED,
            ],
            entry__isnull=True,
        )

        self.stdout.write("=== Audit: Internship Tracking Integrity ===")
        self.stdout.write(f"accepted_without_daily_log={accepted_without_daily_log.count()}")
        self.stdout.write(f"entries_with_assignment_mismatch={entries_with_assignment_mismatch.count()}")
        self.stdout.write(f"assignments_without_enrollment={assignments_without_enrollment.count()}")
        self.stdout.write(f"daily_logs_without_assignment={daily_logs_without_assignment.count()}")
        self.stdout.write(f"expected_days_without_daily_log={expected_days_without_daily_log.count()}")
        self.stdout.write(f"expected_days_with_wrong_daily_log={expected_days_with_wrong_daily_log.count()}")
        self.stdout.write(f"expected_days_with_status_but_no_entry={expected_days_with_status_but_no_entry.count()}")

        self._print_assignment_ids("accepted_without_daily_log", accepted_without_daily_log)
        self._print_entry_ids("entries_with_assignment_mismatch", entries_with_assignment_mismatch)
        self._print_assignment_ids("assignments_without_enrollment", assignments_without_enrollment)
        self._print_daily_log_ids("daily_logs_without_assignment", daily_logs_without_assignment)
        self._print_expected_day_ids("expected_days_without_daily_log", expected_days_without_daily_log)
        self._print_expected_day_ids("expected_days_with_wrong_daily_log", expected_days_with_wrong_daily_log)
        self._print_expected_day_ids("expected_days_with_status_but_no_entry", expected_days_with_status_but_no_entry)

        self.stdout.write("summary anomalies_detected=" + str(
            accepted_without_daily_log.count()
            + entries_with_assignment_mismatch.count()
            + assignments_without_enrollment.count()
            + daily_logs_without_assignment.count()
            + expected_days_without_daily_log.count()
            + expected_days_with_wrong_daily_log.count()
            + expected_days_with_status_but_no_entry.count()
        ))

    def _print_assignment_ids(self, label, queryset):
        ids = list(queryset.order_by("id").values_list("id", flat=True)[:10])
        if ids:
            self.stdout.write(f"{label}_sample_ids={ids}")

    def _print_entry_ids(self, label, queryset):
        ids = list(queryset.order_by("id").values_list("id", flat=True)[:10])
        if ids:
            self.stdout.write(f"{label}_sample_ids={ids}")

    def _print_daily_log_ids(self, label, queryset):
        ids = list(queryset.order_by("id").values_list("id", flat=True)[:10])
        if ids:
            self.stdout.write(f"{label}_sample_ids={ids}")

    def _print_expected_day_ids(self, label, queryset):
        ids = list(queryset.order_by("id").values_list("id", flat=True)[:10])
        if ids:
            self.stdout.write(f"{label}_sample_ids={ids}")
