from django.core.management.base import BaseCommand
from django.db.models import Count

from internships.models import InternshipAssignment


class Command(BaseCommand):
    help = (
        "Verify InternshipAssignment -> enrollment backfill status (read-only).\n\n"
        "Example:\n"
        "  python manage.py verify_assignment_enrollment_backfill"
    )

    def handle(self, *args, **options):
        total_count = InternshipAssignment.objects.count()
        null_qs = InternshipAssignment.objects.filter(enrollment_id__isnull=True)
        null_count = null_qs.count()

        self.stdout.write(f"total_assignments={total_count}")
        self.stdout.write(f"null_enrollment_count={null_count}")

        if null_count == 0:
            self.stdout.write(self.style.SUCCESS("OK: all assignments have enrollment_id populated."))
            return

        self.stdout.write(self.style.WARNING("WARNING: unresolved assignments found (enrollment_id IS NULL)."))

        self.stdout.write("by_academic_year:")
        by_year = (
            null_qs.values("enrollment__school_year__code")
            .annotate(count=Count("id"))
            .order_by("-count", "enrollment__school_year__code")
        )
        for row in by_year:
            year = row["enrollment__school_year__code"] or "<empty>"
            self.stdout.write(f"  {year}: {row['count']}")

        self.stdout.write("top_students:")
        by_student = (
            null_qs.values("student_id")
            .annotate(count=Count("id"))
            .order_by("-count", "student_id")[:20]
        )
        for row in by_student:
            self.stdout.write(f"  student_id={row['student_id']} count={row['count']}")

        sample_ids = list(null_qs.order_by("id").values_list("id", flat=True)[:20])
        self.stdout.write("sample_assignment_ids:")
        for assignment_id in sample_ids:
            self.stdout.write(f"  {assignment_id}")

        raise SystemExit(2)
