from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from users.seed_data.dev_operational_data import seed_dev_operational_data


class Command(BaseCommand):
    help = "Seed deterministic SIGEE dev operational data for end-to-end frontend testing."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError(
                "seed_dev_operational_data is only allowed when DEBUG=True."
            )

        summary = seed_dev_operational_data()
        counters = summary["counters"]

        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("SIGEE dev operational data seeded."))
        self.stdout.write(f"Active school year: {summary['school_year_code']}")
        self.stdout.write("")
        self.stdout.write("Summary:")
        self.stdout.write(
            f"  school years: created={counters['school_years'].created} updated={counters['school_years'].updated}"
        )
        self.stdout.write(f"  users: created={counters['users'].created} updated={counters['users'].updated}")
        self.stdout.write(f"  students: created={counters['students'].created} updated={counters['students'].updated}")
        self.stdout.write(f"  companies: created={counters['companies'].created} updated={counters['companies'].updated}")
        self.stdout.write(
            f"  internships: created={counters['internships'].created} updated={counters['internships'].updated}"
        )
        self.stdout.write(
            f"  applications: created={counters['applications'].created} updated={counters['applications'].updated}"
        )
        self.stdout.write(
            f"  assignments: created={counters['assignments'].created} updated={counters['assignments'].updated}"
        )
        self.stdout.write(
            f"  timesheets: created={counters['timesheets'].created} updated={counters['timesheets'].updated}"
        )
        self.stdout.write(f"  invites: created={counters['invites'].created} updated={counters['invites'].updated}")
        self.stdout.write(
            f"  consent documents: created={counters['consent_documents'].created} updated={counters['consent_documents'].updated}"
        )
        self.stdout.write("")
        self.stdout.write("Login references:")
        self.stdout.write(
            f"  Super Director: email={summary['users']['super_director']['email']} password={summary['users']['super_director']['password']}"
        )
        self.stdout.write(
            f"  Utilizador de demonstração com duplo contexto: email={summary['users']['dual_context_super_director']['email']} password={summary['users']['dual_context_super_director']['password']}"
        )
        self.stdout.write(
            f"  Diretor Turismo: email={summary['users']['director_turismo']['email']} password={summary['users']['director_turismo']['password']}"
        )
        self.stdout.write(
            f"  Diretor Informatica: email={summary['users']['director_informatica']['email']} password={summary['users']['director_informatica']['password']}"
        )
        self.stdout.write(
            f"  Diretor Mecanica: email={summary['users']['director_mecanica']['email']} password={summary['users']['director_mecanica']['password']}"
        )
        self.stdout.write(
            f"  Diretora Marketing: email={summary['users']['director_marketing']['email']} password={summary['users']['director_marketing']['password']}"
        )
        self.stdout.write("  Students:")
        for student in summary["users"]["students"][:2]:
            self.stdout.write(f"    - email={student['email']} password={student['password']}")
