from django.core.management.base import BaseCommand

from internships.services.assignment_retention import archive_expired_completed_assignments


class Command(BaseCommand):
    help = (
        "Mark completed or closed-early internship assignments as archived after retention expiry.\n\n"
        "This command is non-destructive: it only sets archived_at and writes audit events. "
        "It does not delete database rows or media files."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report matching assignments without setting archived_at.",
        )

    def handle(self, *args, **options):
        result = archive_expired_completed_assignments(dry_run=options["dry_run"])
        self.stdout.write(f"candidates={result['candidates']}")
        self.stdout.write(f"archived={result['archived']}")
        if options["dry_run"]:
            self.stdout.write(self.style.WARNING("Dry run - nothing archived."))
        else:
            self.stdout.write(self.style.SUCCESS("Assignment archive pass complete."))
