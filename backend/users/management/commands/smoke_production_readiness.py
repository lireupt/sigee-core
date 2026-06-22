from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import DatabaseError, connection

from users.models import DomainEvent, SchoolYear
from users.utils.school_years import ActiveSchoolYearResolutionError, get_active_school_year


class Command(BaseCommand):
    help = (
        "Run read-only production readiness smoke checks.\n\n"
        "Exit codes:\n"
        "  0 = success\n"
        "  2 = configuration error\n"
        "  3 = database error\n"
    )

    def handle(self, *args, **options):
        self.stdout.write("=== Smoke: Production Readiness (read-only) ===")

        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
            self.stdout.write("[OK] Database connectivity")
        except Exception as exc:
            self.stderr.write(f"[FAIL] Database connectivity: {exc}")
            raise SystemExit(3)

        config_errors = []
        require_active = bool(getattr(settings, "REQUIRE_ACTIVE_SCHOOL_YEAR", True))
        active_count = SchoolYear.objects.filter(status=SchoolYear.STATUS_ACTIVE).count()

        if require_active:
            if active_count != 1:
                config_errors.append(
                    f"REQUIRE_ACTIVE_SCHOOL_YEAR=True exige exatamente 1 ano letivo ativo; encontrados={active_count}."
                )
                self.stderr.write(f"[FAIL] Active SchoolYear count={active_count} (strict)")
            else:
                self.stdout.write("[OK] Active SchoolYear count=1 (strict)")
        else:
            self.stdout.write(
                f"[WARN] REQUIRE_ACTIVE_SCHOOL_YEAR=False; active_count={active_count} (fallback permitido)."
            )

        try:
            resolved_year = get_active_school_year()
            self.stdout.write(f"[OK] Resolver get_active_school_year -> {resolved_year.code}")
        except ActiveSchoolYearResolutionError as exc:
            config_errors.append(str(exc))
            self.stderr.write(f"[FAIL] Resolver get_active_school_year: {exc}")

        try:
            event_count = DomainEvent.objects.count()
            self.stdout.write(f"[OK] DomainEvent table reachable (count={event_count})")
        except DatabaseError as exc:
            self.stdout.write(f"[WARN] DomainEvent check skipped: {exc}")

        if config_errors:
            self.stderr.write("[FAIL] Configuration readiness checks failed.")
            raise SystemExit(2)

        self.stdout.write(self.style.SUCCESS("[OK] Production readiness smoke checks passed."))
