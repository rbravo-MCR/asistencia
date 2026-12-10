from datetime import date, time, timedelta

from django.db import migrations
from django.db.models import F


def fill_weekday_hours(apps, schema_editor):
    db = schema_editor.connection.alias
    assignment = apps.get_model("planning", "ShiftAssignment").objects.using(db)
    slots = apps.get_model("planning", "ShiftSlot").objects.using(db)
    pending = assignment.filter(
        modality="ONSITE", on_call=False, slot_id=None, date__iso_week_day__lte=5
    )
    for day in list(pending.values_list("date", flat=True).distinct()):
        slot = slots.filter(date=day, start=time(8), end=time(17)).order_by("id").first()
        if slot is None:
            slot = slots.create(date=day, label="Presencial", start=time(8), end=time(17))
        # Preserve any established overnight duty when reconciling old daily assignments.
        if day == date.min:
            pending.filter(date=day).update(slot_id=slot.pk)
            continue

        collisions = assignment.filter(
            date=day - timedelta(days=1), slot__end__lt=F("slot__start"), slot__end__gt=time(8)
        ).values("employee_id")
        pending.filter(date=day).exclude(employee_id__in=collisions).update(slot_id=slot.pk)


class Migration(migrations.Migration):
    dependencies = [("planning", "0002_shift_calendar")]
    operations = [migrations.RunPython(fill_weekday_hours, migrations.RunPython.noop)]
