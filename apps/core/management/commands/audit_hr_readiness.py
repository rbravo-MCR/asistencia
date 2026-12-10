from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.core.services import audit_hr_readiness


class Command(BaseCommand):
    help = "Verifica los datos reales de RH y operación antes del piloto o salida a producción."

    def add_arguments(self, parser):
        parser.add_argument(
            "--year",
            type=int,
            default=None,
            help="Año de referencia para validar festivos (por defecto el actual).",
        )
        parser.add_argument(
            "--strict",
            action="store_true",
            help="Devuelve código de error si existen hallazgos bloqueantes.",
        )

    def handle(self, *args, **options):
        year = options["year"] or timezone.localdate().year
        report = audit_hr_readiness(reference_year=year)

        self.stdout.write(
            f"Resumen: {report.active_employees} empleados activos, "
            f"{report.active_centers} centros activos, "
            f"{report.active_holidays} festivos activos en {year}."
        )

        if not report.findings:
            self.stdout.write(self.style.SUCCESS("OK: Sin pendientes de configuración para RH."))
            return

        for finding in report.findings:
            level = "BLOQUEANTE" if finding.blocking else "AVISO"
            style = self.style.ERROR if finding.blocking else self.style.WARNING
            self.stdout.write(style(f"[{level}] {finding.code}: {finding.message}"))

        if options["strict"] and report.has_blocking_issues:
            raise CommandError("Existen hallazgos bloqueantes antes de pasar a producción.")
