from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from users.models import SchoolYear


class Command(BaseCommand):
    help = (
        "Ativa um SchoolYear pelo seu code, fechando qualquer outro ano ativo. "
        "Idempotente. Use --create para criar o ano caso não exista."
    )

    def add_arguments(self, parser):
        parser.add_argument("code", help="Código do ano letivo (ex.: 2025/2026).")
        parser.add_argument(
            "--create",
            action="store_true",
            help="Cria o SchoolYear se não existir (requer --starts e --ends).",
        )
        parser.add_argument(
            "--starts",
            type=date.fromisoformat,
            help="Data de início (YYYY-MM-DD), apenas com --create.",
        )
        parser.add_argument(
            "--ends",
            type=date.fromisoformat,
            help="Data de fim (YYYY-MM-DD), apenas com --create.",
        )

    def handle(self, *args, **options):
        code = options["code"]
        create = options["create"]
        starts = options["starts"]
        ends = options["ends"]

        with transaction.atomic():
            try:
                target = SchoolYear.objects.select_for_update().get(code=code)
            except SchoolYear.DoesNotExist:
                if not create:
                    raise CommandError(
                        f"SchoolYear '{code}' não existe. "
                        "Use --create --starts YYYY-MM-DD --ends YYYY-MM-DD para criar."
                    )
                if not (starts and ends):
                    raise CommandError("--create exige --starts e --ends.")
                target = SchoolYear.objects.create(
                    code=code,
                    starts_on=starts,
                    ends_on=ends,
                    status=SchoolYear.STATUS_PLANNED,
                )

            others = (
                SchoolYear.objects.select_for_update()
                .exclude(pk=target.pk)
                .filter(status=SchoolYear.STATUS_ACTIVE)
            )
            for other in others:
                other.status = SchoolYear.STATUS_CLOSED
                other.save(update_fields=["status"])

            if target.status != SchoolYear.STATUS_ACTIVE:
                target.status = SchoolYear.STATUS_ACTIVE
                target.save(update_fields=["status"])

        self.stdout.write(self.style.SUCCESS(f"Ano letivo ativo: {target.code}"))
