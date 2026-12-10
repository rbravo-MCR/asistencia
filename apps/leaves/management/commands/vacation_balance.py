from django.core.management.base import BaseCommand, CommandError

from apps.employees.models import Employee
from apps.identity.models import User
from apps.leaves.domain.workflow import LeaveDomainError
from apps.leaves.models import BalanceMovement
from apps.leaves.services.balances import adjust_vacation_balance


class Command(BaseCommand):
    help = "Asigna o ajusta el saldo de vacaciones de un empleado dejando movimiento auditable."

    def add_arguments(self, parser):
        parser.add_argument("--employee", required=True, help="Número de empleado")
        parser.add_argument("--days", required=True, type=int, help="Días a sumar o restar")
        parser.add_argument("--actor", required=True, help="Correo del usuario que registra")
        parser.add_argument(
            "--kind",
            default=BalanceMovement.Kind.GRANT,
            choices=(BalanceMovement.Kind.GRANT, BalanceMovement.Kind.ADJUSTMENT),
        )
        parser.add_argument("--note", required=True, help="Motivo o respaldo del movimiento")

    def handle(self, *args, **options):
        try:
            employee = Employee.objects.get(employee_number=options["employee"])
        except Employee.DoesNotExist as exc:
            raise CommandError(f"Empleado inexistente: {options['employee']}") from exc

        try:
            actor = User.objects.get(email__iexact=options["actor"])
        except User.DoesNotExist as exc:
            raise CommandError(f"Usuario inexistente: {options['actor']}") from exc

        try:
            movement = adjust_vacation_balance(
                employee,
                delta_days=options["days"],
                actor=actor,
                kind=options["kind"],
                note=options["note"],
            )
        except LeaveDomainError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(
            self.style.SUCCESS(
                f"{employee.employee_number}: disponibles={movement.available_after}, "
                f"en trámite={movement.reserved_after}, utilizados={movement.used_after}"
            )
        )
