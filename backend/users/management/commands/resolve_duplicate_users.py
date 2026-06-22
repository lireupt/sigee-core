from django.core.management.base import BaseCommand, CommandError

from users.services.duplicate_users import apply_duplicate_merge_plan, build_duplicate_merge_plan


class Command(BaseCommand):
    help = "Dry-run or apply conservative duplicate-user resolution for one email."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True, help="Duplicate email to inspect.")
        parser.add_argument("--survivor-id", type=int, dest="survivor_id")
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Apply the merge only when the plan is explicitly safe.",
        )

    def handle(self, *args, **options):
        email = options["email"]
        survivor_id = options.get("survivor_id")
        apply_mode = options.get("apply", False)

        plan = build_duplicate_merge_plan(email, survivor_id=survivor_id)

        self.stdout.write(f"=== Resolve duplicate users: {plan.email} ===")
        self.stdout.write(
            f"classification={plan.classification.category} "
            f"suggested_survivor_id={plan.classification.suggested_survivor_id} "
            f"selected_survivor_id={plan.survivor_id}"
        )

        for user in plan.classification.users:
            self.stdout.write(
                f"user id={user.user_id} username={user.username} role={user.role} "
                f"active={user.is_active} shell={user.shell} "
                f"profiles=student:{user.student_profile} director:{user.director_profile} company:{user.company_profile} "
                f"accepted_assignments={user.accepted_assignment_count} daily_logs={user.daily_log_count}"
            )

        if plan.reassignment_counts:
            self.stdout.write("reassignments:")
            for key in sorted(plan.reassignment_counts):
                self.stdout.write(f"  - {key}: {plan.reassignment_counts[key]}")

        if plan.tombstone_emails:
            self.stdout.write("tombstones:")
            for loser_id, tombstone in sorted(plan.tombstone_emails.items()):
                self.stdout.write(f"  - loser_id={loser_id} -> {tombstone}")

        if plan.notes:
            self.stdout.write("notes:")
            for note in plan.notes:
                self.stdout.write(f"  - {note}")

        if plan.blockers:
            self.stdout.write("blockers:")
            for blocker in plan.blockers:
                self.stdout.write(f"  - {blocker}")

        if not apply_mode:
            self.stdout.write(
                f"summary dry_run=True can_apply={plan.can_apply} loser_count={len(plan.loser_ids)}"
            )
            return

        if not plan.can_apply:
            raise CommandError("Duplicate set is not safe to auto-apply. Resolve blockers manually.")

        applied_plan = apply_duplicate_merge_plan(plan)
        self.stdout.write(
            f"summary dry_run=False applied=True remaining_duplicates="
            f"{len([user for user in applied_plan.classification.users if user.email.lower() == applied_plan.email.lower()])}"
        )
