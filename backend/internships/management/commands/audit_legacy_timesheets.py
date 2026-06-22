from django.core.management.base import BaseCommand

from internships.models import InternshipAssignment, TimesheetEntry
from internships.services.progress_metrics import assignment_progress_snapshot


class Command(BaseCommand):
    help = (
        "Read-only audit for legacy TimesheetEntry usage.\n\n"
        "Reports which accepted assignments still have legacy timesheets, whether "
        "they also have canonical daily-log activity, and which source currently "
        "wins for progress calculations."
    )

    def handle(self, *args, **options):
        assignments = (
            InternshipAssignment.objects.filter(status=InternshipAssignment.STATUS_ACCEPTED)
            .select_related(
                "internship",
                "internship__company",
                "enrollment",
                "enrollment__school_year",
                "enrollment__student_profile__user",
                "daily_log",
            )
        )

        assignments_with_legacy = []
        overlapping_assignments = 0
        canonical_wins = 0
        fallback_assignments = 0

        self.stdout.write("=== Audit: Legacy Timesheet Usage ===")
        for assignment in assignments:
            student = getattr(getattr(assignment.enrollment, "student_profile", None), "user", None)
            if not student:
                continue
            timesheet_count = TimesheetEntry.objects.filter(
                internship=assignment.internship,
                student=student,
            ).count()
            if timesheet_count <= 0:
                continue
            assignments_with_legacy.append(assignment.id)
            progress = assignment_progress_snapshot(assignment)
            has_daily_log_activity = progress["source"] == "daily_log"
            if has_daily_log_activity:
                overlapping_assignments += 1
                canonical_wins += 1
            else:
                fallback_assignments += 1
            self.stdout.write(
                "assignment="
                f"{assignment.id} student={student.email} school_year={assignment.enrollment.school_year.code} "
                f"legacy_timesheets={timesheet_count} daily_log_source={progress['source']} "
                f"submitted_minutes={progress['submitted_minutes']} approved_minutes={progress['approved_minutes']}"
            )

        self.stdout.write(
            "summary "
            f"assignments_with_legacy={len(assignments_with_legacy)} "
            f"overlap_with_daily_log={overlapping_assignments} "
            f"canonical_wins={canonical_wins} "
            f"legacy_fallback_only={fallback_assignments}"
        )
