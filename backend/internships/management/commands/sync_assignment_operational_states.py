from django.core.management.base import BaseCommand

from internships.models import InternshipAssignment
from internships.services.operational_responsibility import sync_assignment_operational_state


class Command(BaseCommand):
    help = (
        "Synchronize persisted InternshipAssignment.assignment_operational_state values.\n\n"
        "Examples:\n"
        "  python manage.py sync_assignment_operational_states --dry-run\n"
        "  python manage.py sync_assignment_operational_states --company-id 4\n"
        "  python manage.py sync_assignment_operational_states --school-year-id 1"
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report changes without writing them.",
        )
        parser.add_argument(
            "--company-id",
            type=int,
            help="Limit to assignments whose internship belongs to this CompanyProfile id.",
        )
        parser.add_argument(
            "--school-year-id",
            type=int,
            help="Limit to assignments whose enrollment school year has this id.",
        )

    def handle(self, *args, **options):
        dry_run = bool(options["dry_run"])
        qs = InternshipAssignment.objects.select_related(
            "internship",
            "internship__company",
            "company_tutor",
            "company_tutor__company_tutor",
            "enrollment",
            "enrollment__school_year",
        ).order_by("id")
        company_id = options.get("company_id")
        if company_id:
            qs = qs.filter(internship__company_id=company_id)
        school_year_id = options.get("school_year_id")
        if school_year_id:
            qs = qs.filter(enrollment__school_year_id=school_year_id)

        total = 0
        changed = 0
        unchanged = 0
        by_transition = {}

        for assignment in qs.iterator(chunk_size=500):
            total += 1
            previous_state = assignment.assignment_operational_state
            sync_assignment_operational_state(assignment, save=False)
            new_state = assignment.assignment_operational_state
            if previous_state == new_state:
                unchanged += 1
                continue
            changed += 1
            transition = f"{previous_state}->{new_state}"
            by_transition[transition] = by_transition.get(transition, 0) + 1
            if not dry_run:
                InternshipAssignment.objects.filter(pk=assignment.pk).update(
                    assignment_operational_state=new_state
                )
            self.stdout.write(f"{assignment.pk}: {transition}")

        self.stdout.write(f"total={total}")
        self.stdout.write(f"changed={changed}")
        self.stdout.write(f"unchanged={unchanged}")
        self.stdout.write(f"dry_run={str(dry_run).lower()}")
        if by_transition:
            self.stdout.write("transitions:")
            for transition, count in sorted(by_transition.items()):
                self.stdout.write(f"  {transition}: {count}")
        if dry_run:
            self.stdout.write(self.style.WARNING("DRY-RUN: no assignments were updated."))
        else:
            self.stdout.write(self.style.SUCCESS("Operational states synchronized."))
