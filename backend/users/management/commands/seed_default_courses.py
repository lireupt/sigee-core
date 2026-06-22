from django.core.management.base import BaseCommand

from users.seed_data.default_courses import seed_default_courses


class Command(BaseCommand):
    help = "Seed default professional courses (idempotent)."

    def handle(self, *args, **options):
        created = seed_default_courses(force=True)
        self.stdout.write(self.style.SUCCESS(f"Default courses seeded: {created} created"))
