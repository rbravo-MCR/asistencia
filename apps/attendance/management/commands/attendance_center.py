from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.attendance.models import WorkCenter
from apps.employees.models import Employee


class Command(BaseCommand):
    help = "Configura un centro de marcaje y las autorizaciones por número de empleado."

    def add_arguments(self, parser):
        parser.add_argument("name")
        parser.add_argument("--latitude", type=float)
        parser.add_argument("--longitude", type=float)
        parser.add_argument("--radius", type=int, dest="radius_m")
        parser.add_argument("--max-accuracy", type=int, dest="max_accuracy_m")
        parser.add_argument("--status", choices=("active", "inactive"))
        parser.add_argument("--authorize", action="append", default=[])
        parser.add_argument("--revoke", action="append", default=[])

    @transaction.atomic
    def handle(self, *args, **options):
        name = options["name"].strip()
        if not name:
            raise CommandError("Indica el nombre del centro.")
        authorize = set(options["authorize"])
        revoke = set(options["revoke"])
        if authorize & revoke:
            raise CommandError(
                "Un empleado no puede recibir y perder acceso en la misma operación."
            )
        numbers = authorize | revoke
        employees = dict(
            Employee.objects.select_for_update()
            .filter(employee_number__in=numbers)
            .order_by("pk")
            .values_list("employee_number", "pk")
        )
        if missing := numbers - employees.keys():
            raise CommandError(f"Números de empleado inexistentes: {', '.join(sorted(missing))}.")

        fields = ("latitude", "longitude", "radius_m", "max_accuracy_m")
        values = {field: options[field] for field in fields if options[field] is not None}
        if options["status"]:
            values["is_active"] = options["status"] == "active"
        centers = WorkCenter.objects.select_for_update()
        center = centers.filter(name=name).first()
        if center is None:
            if not {"latitude", "longitude"} <= values.keys():
                raise CommandError("Para crear el centro indica latitud y longitud.")
            draft = WorkCenter(name=name, **values)
            self.validate(draft)
            center, _ = centers.get_or_create(name=name, defaults=values)
        for field, value in values.items():
            setattr(center, field, value)
        self.validate(center)
        if values:
            center.save(update_fields=values.keys())
        center.employees.add(*(employees[number] for number in authorize))
        center.employees.remove(*(employees[number] for number in revoke))
        self.stdout.write(self.style.SUCCESS(f"Centro guardado: {center.name}"))

    @staticmethod
    def validate(center):
        try:
            center.full_clean(exclude=("employees",), validate_unique=False)
        except ValidationError as exc:
            raise CommandError(" ".join(exc.messages)) from exc
