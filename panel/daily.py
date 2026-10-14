"""Kunlik davomat jadvali va bosh sahifa ko'rsatkichlari (so'rov paytida hisoblanadi).

"Kelmagan" yozuvlari hali avtomatik yaratilmaydi — shuning uchun shu yerda ish jadvalidan hisoblanadi:
faol xodim, shu hafta kuni smenasida ish kuni, `Attendance` yozuvi yo'q → smena tugagan bo'lsa "kelmadi",
aks holda "kutilmoqda". Bayram kunlari (`Holiday`) hali hisobga olinmaydi.
"""

from dataclasses import dataclass
from datetime import date, datetime

from django.utils import timezone

from attendance.models import Attendance
from attendance.stats import worked_minutes_of

PRESENT = "present"
LATE = "late"
ABSENT = "absent"
WAITING = "waiting"
DAY_OFF = "day_off"
STATUSES = (PRESENT, LATE, ABSENT, WAITING, DAY_OFF)


@dataclass
class DailyRow:
    employee: object
    status: str
    expected_start: datetime | None
    expected_end: datetime | None
    attendance: Attendance | None

    @property
    def worked_minutes(self) -> int | None:
        return worked_minutes_of(self.attendance) if self.attendance else None


def daily_rows(employees, day: date, now: datetime | None = None) -> list[DailyRow]:
    now = now or timezone.now()
    tz = timezone.get_current_timezone()
    employees = list(
        employees.filter(is_active=True).select_related("user", "branch", "shift").prefetch_related("shift__days")
    )
    records = {a.employee_id: a for a in Attendance.objects.filter(employee__in=employees, date=day)}

    rows = []
    for employee in employees:
        shift_day = next((d for d in employee.shift.days.all() if d.weekday == day.weekday()), None)
        start = datetime.combine(day, shift_day.start_time, tz) if shift_day else None
        end = datetime.combine(day, shift_day.end_time, tz) if shift_day else None
        record = records.get(employee.pk)
        if record and record.check_in_at:
            status = LATE if record.check_in_status == Attendance.CheckInStatus.LATE else PRESENT
            start, end = record.expected_start, record.expected_end
        elif record and record.status == Attendance.Status.ABSENT:
            status = ABSENT
        elif shift_day is None:
            status = DAY_OFF
        else:
            status = ABSENT if now > end else WAITING
        rows.append(DailyRow(employee, status, start, end, record))

    order = {LATE: 0, ABSENT: 1, WAITING: 2, PRESENT: 3, DAY_OFF: 4}
    rows.sort(key=lambda r: (order[r.status], r.employee.user.last_name, r.employee.user.first_name))
    return rows


def summary(rows: list[DailyRow]) -> dict:
    counts = {status: 0 for status in STATUSES}
    for row in rows:
        counts[row.status] += 1
    scheduled = len(rows) - counts[DAY_OFF]
    return {
        "employees": len(rows),
        "scheduled": scheduled,
        "came": counts[PRESENT] + counts[LATE],
        "on_time": counts[PRESENT],
        "late": counts[LATE],
        "absent": counts[ABSENT],
        "waiting": counts[WAITING],
        "day_off": counts[DAY_OFF],
        "checked_out": sum(1 for r in rows if r.attendance and r.attendance.check_out_at),
    }
