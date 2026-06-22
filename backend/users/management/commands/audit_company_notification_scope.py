from django.core.management.base import BaseCommand

from users.services.notification_recipients import audit_company_notification_scope_cases


class Command(BaseCommand):
    help = (
        "Read-only audit for pending company notification scope.\n\n"
        "Reports pending company cases where Super Director notification routing "
        "cannot be scoped from explicit company course scope, requested courses, "
        "active school year, or active operational group supervisor membership."
    )

    def handle(self, *args, **options):
        rows = audit_company_notification_scope_cases()

        self.stdout.write("=== Audit: Company Notification Scope ===")
        if not rows:
            self.stdout.write("No pending company notification scope gaps found.")
            self.stdout.write("summary scope_gaps=0 broad_fallback_cases=0")
            return

        broad_fallback_count = sum(1 for row in rows if row["fallback_would_be_used"])
        for row in rows:
            self.stdout.write(
                "company "
                f"id={row['company_id']} "
                f"uuid={row['company_uuid']} "
                f"name={row['company_name']} "
                f"status={row['status']} "
                f"onboarding_submitted={row['onboarding_submitted']} "
                f"profile_completed={row['profile_completed']} "
                f"reasons={','.join(row['reasons'])} "
                f"fallback_would_be_used={row['fallback_would_be_used']} "
                f"recommended_action=\"{row['recommended_action']}\""
            )

        self.stdout.write(f"summary scope_gaps={len(rows)} broad_fallback_cases={broad_fallback_count}")
