"""
Admin command to clear an account lockout caused by brute-force protection.

Usage:
    python manage.py unlock_account user@example.com
    python manage.py unlock_account user@example.com --by-user-id 42

Writes a WARNING-level audit log entry (`account_lockout.admin_reset`) so the
unlock can be traced after the fact.
"""

from django.core.management.base import BaseCommand

from core.security.account_lockout import reset_lockout


class Command(BaseCommand):
    help = "Clear an account-lockout entry for the given email."

    def add_arguments(self, parser):
        parser.add_argument("email", help="Email address whose lockout should be cleared.")
        parser.add_argument(
            "--by-user-id",
            type=int,
            default=None,
            help="Optional: the admin user_id performing the reset (for the audit log).",
        )

    def handle(self, *args, **options):
        email = (options["email"] or "").strip()
        if not email:
            self.stderr.write(self.style.ERROR("Email is required."))
            return

        # Minimal actor stub so the audit log records who triggered the reset
        # without requiring a full DB lookup.
        actor = None
        actor_id = options.get("by_user_id")
        if actor_id:
            actor = type("Actor", (), {"id": actor_id})()

        cleared = reset_lockout(email, actor=actor)
        if cleared:
            self.stdout.write(self.style.SUCCESS(f"Lockout cleared for {email}."))
        else:
            self.stdout.write(self.style.WARNING(f"No active lockout found for {email}."))
