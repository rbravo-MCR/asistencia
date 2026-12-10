from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.core.services import seed_mexican_holidays


class Command(BaseCommand):
    help = "Carga los días festivos oficiales de México (LFT Art. 74) de forma idempotente."

    def add_arguments(self, parser):
        parser.add_argument(
            "--year",
            action="append",
            type=int,
            dest="years",
            help="Año a cargar (se puede repetir). Por defecto usa el año actual.",
        )

    def handle(self, *args, **options):
        years = options["years"] or [timezone.localdate().year]
        for year in sorted(set(years)):
            created, existing = seed_mexican_holidays(year)
            self.stdout.write(
                self.style.SUCCESS(
                    f"Festivos {year}: {created} creados, {existing} ya existentes."
                )
            )
