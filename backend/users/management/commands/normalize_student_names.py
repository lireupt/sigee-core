import re

from django.core.management.base import BaseCommand

from users.models import StudentDetails, StudentProfile
from users.utils.student_identifiers import clean_student_display_name, extract_process_number


PREFIX_RE = re.compile(r"^(?:a\d+|\d+)\s+", re.IGNORECASE)


class Command(BaseCommand):
    help = "List or normalize stored student names that start with process/account prefixes."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="List proposed changes without saving them.")
        parser.add_argument("--apply", action="store_true", help="Persist proposed name normalizations.")

    def handle(self, *args, **options):
        apply_changes = bool(options.get("apply"))
        dry_run = bool(options.get("dry_run")) or not apply_changes
        changes = []

        profiles = StudentProfile.objects.select_related("user", "details").all()
        for profile in profiles.iterator():
            user = profile.user
            details = getattr(profile, "details", None)
            process_number = (
                getattr(details, "student_number", "")
                or getattr(profile, "student_number", "")
                or extract_process_number(user.email)
            )

            user_name = (user.get_full_name() or "").strip()
            self._collect_change(changes, "user", user.id, user.email, process_number, user_name)

            if isinstance(details, StudentDetails):
                detail_name = (details.full_name or "").strip()
                self._collect_change(changes, "details", user.id, user.email, process_number, detail_name, details)

        for change in changes:
            self.stdout.write(
                "id={id} source={source} email={email} processo={process} atual={current!r} proposto={proposed!r}".format(
                    **change
                )
            )
            if apply_changes:
                self._apply_change(change)

        mode = "dry-run" if dry_run else "apply"
        self.stdout.write(self.style.SUCCESS(f"{len(changes)} proposed change(s) listed ({mode})."))

    def _collect_change(self, changes, source, user_id, email, process_number, current, details=None):
        if not current or not PREFIX_RE.match(current):
            return
        proposed = clean_student_display_name(current, email=email, process_number=process_number)
        if not proposed or proposed == current:
            return
        changes.append(
            {
                "source": source,
                "id": user_id,
                "email": email,
                "process": process_number,
                "current": current,
                "proposed": proposed,
                "details": details,
            }
        )

    def _apply_change(self, change):
        if change["source"] == "details":
            details = change["details"]
            details.full_name = change["proposed"]
            details.save(update_fields=["full_name"])
            return

        profile = StudentProfile.objects.select_related("user").get(user_id=change["id"])
        first, _, last = change["proposed"].partition(" ")
        profile.user.first_name = first
        profile.user.last_name = last
        profile.user.save(update_fields=["first_name", "last_name"])
