from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db.models import Count
from django.db.models.functions import Lower, Trim

from users.models import StudentEnrollment


class Command(BaseCommand):
    help = (
        "Read-only audit for duplicate user emails.\n\n"
        "Reports duplicate emails, the users involved, and whether they already\n"
        "have school/company profiles or enrollments. This command never mutates\n"
        "data and is intended to prepare a future unique-email migration."
    )

    def handle(self, *args, **options):
        user_model = get_user_model()
        duplicates = list(
            user_model.objects.annotate(email_normalized=Lower(Trim("email")))
            .exclude(email_normalized="")
            .values("email_normalized")
            .annotate(user_count=Count("id"))
            .filter(user_count__gt=1)
            .order_by("email_normalized")
        )

        self.stdout.write("=== Audit: Duplicate User Emails ===")
        if not duplicates:
            self.stdout.write("No duplicate emails found.")
            self.stdout.write("summary duplicate_emails=0 users_involved=0 active_users=0")
            return

        total_users_involved = 0
        total_active_users = 0
        for row in duplicates:
            email = row["email_normalized"]
            users = list(
                user_model.objects.annotate(email_normalized=Lower(Trim("email")))
                .filter(email_normalized=email)
                .select_related("student_profile", "director_profile", "company_profile")
                .order_by("id")
            )
            total_users_involved += len(users)
            total_active_users += sum(1 for user in users if user.is_active)
            self.stdout.write(f"email={email} duplicates={len(users)}")
            for user in users:
                has_student_profile = hasattr(user, "student_profile")
                has_director_profile = hasattr(user, "director_profile")
                has_company_profile = hasattr(user, "company_profile")
                enrollments_count = (
                    StudentEnrollment.objects.filter(student_profile=user.student_profile).count()
                    if has_student_profile
                    else 0
                )
                self.stdout.write(
                    "  - "
                    f"id={user.id} username={user.username} active={user.is_active} role={user.role} "
                    f"student_profile={has_student_profile} director_profile={has_director_profile} "
                    f"company_profile={has_company_profile} enrollments={enrollments_count}"
                )

        self.stdout.write(
            "summary "
            f"duplicate_emails={len(duplicates)} "
            f"users_involved={total_users_involved} "
            f"active_users={total_active_users}"
        )
