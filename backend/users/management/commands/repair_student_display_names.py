from django.core.management.base import BaseCommand

from users.models import StudentDetails, StudentProfile
from users.utils.student_identifiers import extract_process_number, normalize_student_display_name


class Command(BaseCommand):
    help = "Remove institutional account prefixes from stored student names."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Show changes without saving them.")

    def handle(self, *args, **options):
        dry_run = bool(options.get("dry_run"))
        changed = 0
        profiles = StudentProfile.objects.select_related("user", "details").all()
        for profile in profiles.iterator():
            user = profile.user
            process_number = profile.student_number or extract_process_number(user.email)
            current_user_name = (user.get_full_name() or "").strip()
            cleaned_user_name = normalize_student_display_name(
                current_user_name,
                email=user.email,
                process_number=process_number,
            )
            if current_user_name and cleaned_user_name and cleaned_user_name != current_user_name:
                changed += 1
                self.stdout.write(f"user:{user.id} {current_user_name!r} -> {cleaned_user_name!r}")
                if not dry_run:
                    first, _, last = cleaned_user_name.partition(" ")
                    user.first_name = first
                    user.last_name = last
                    user.save(update_fields=["first_name", "last_name"])

            details = getattr(profile, "details", None)
            if isinstance(details, StudentDetails):
                current_detail_name = (details.full_name or "").strip()
                cleaned_detail_name = normalize_student_display_name(
                    current_detail_name,
                    email=user.email,
                    process_number=process_number,
                )
                if current_detail_name and cleaned_detail_name and cleaned_detail_name != current_detail_name:
                    changed += 1
                    self.stdout.write(f"details:{details.id} {current_detail_name!r} -> {cleaned_detail_name!r}")
                    if not dry_run:
                        details.full_name = cleaned_detail_name
                        details.save(update_fields=["full_name"])

        suffix = "would be updated" if dry_run else "updated"
        self.stdout.write(self.style.SUCCESS(f"{changed} name value(s) {suffix}."))
