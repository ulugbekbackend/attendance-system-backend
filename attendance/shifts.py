from dataclasses import dataclass
from datetime import date, datetime

from django.utils import timezone


@dataclass(frozen=True)
class ShiftWindow:
    date: date
    start: datetime
    end: datetime
    grace_minutes: int


def get_shift_window(employee, day: date) -> ShiftWindow | None:
    """Xodimning shu kungi ish vaqti (server vaqt zonasi). Smenada shu hafta kuni yo'q bo'lsa — dam olish (None)."""
    shift_day = employee.shift.days.filter(weekday=day.weekday()).first()
    if shift_day is None:
        return None
    tz = timezone.get_current_timezone()
    return ShiftWindow(
        date=day,
        start=datetime.combine(day, shift_day.start_time, tz),
        end=datetime.combine(day, shift_day.end_time, tz),
        grace_minutes=employee.shift.grace_minutes,
    )
