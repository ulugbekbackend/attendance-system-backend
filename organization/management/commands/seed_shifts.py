from datetime import time

from django.core.management.base import BaseCommand
from django.db import transaction

from organization.models import Shift, ShiftDay

WEEKDAYS = range(0, 5)  # Du-Ju
SATURDAY = 5

# Boshlang'ich smenalar. Vaqtlar keyin admin'dan o'zgartiriladi.
SHIFTS = {
    "9:00-17:00": {**{d: (time(9), time(17)) for d in WEEKDAYS}, SATURDAY: (time(9), time(15))},
    "9:00-18:00": {**{d: (time(9), time(18)) for d in WEEKDAYS}, SATURDAY: (time(9), time(15))},
}


class Command(BaseCommand):
    help = "Boshlang'ich smenalarni yaratadi. Mavjud smenalarga tegmaydi (qayta ishga tushirish xavfsiz)."

    @transaction.atomic
    def handle(self, *args, **options):
        for name, days in SHIFTS.items():
            shift, created = Shift.objects.get_or_create(name=name)
            if not created:
                self.stdout.write(f"'{name}' allaqachon bor - o'tkazib yuborildi.")
                continue
            ShiftDay.objects.bulk_create(
                ShiftDay(shift=shift, weekday=weekday, start_time=start, end_time=end)
                for weekday, (start, end) in days.items()
            )
            self.stdout.write(self.style.SUCCESS(f"'{name}' yaratildi ({len(days)} ish kuni)."))
