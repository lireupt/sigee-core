from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Count
from django.db.models.functions import Lower, Trim


class Command(BaseCommand):
    help = "Fail readiness if duplicate user emails still exist."

    def handle(self, *args, **options):
        user_model = get_user_model()
        duplicates = list(
            user_model.objects.annotate(email_normalized=Lower(Trim("email")))
            .exclude(email_normalized="")
            .values("email_normalized")
            .annotate(total=Count("id"))
            .filter(total__gt=1)
            .order_by("email_normalized")
        )

        self.stdout.write("=== User Email Uniqueness Readiness ===")
        if duplicates:
            for row in duplicates:
                self.stdout.write(f"duplicate email={row['email_normalized']} count={row['total']}")
            self.stdout.write(
                f"summary ready=False duplicate_emails={len(duplicates)}"
            )
            raise CommandError("User email uniqueness is NOT ready: duplicate emails still exist.")

        self.stdout.write("No duplicate emails found.")
        self.stdout.write("summary ready=True duplicate_emails=0")
