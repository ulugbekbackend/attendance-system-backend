"""Kunlik davomat jadvali va bosh sahifa ko'rsatkichlari (so'rov paytida hisoblanadi).

"Kelmagan" yozuvlari hali avtomatik yaratilmaydi — shuning uchun shu yerda ish jadvalidan hisoblanadi:
faol xodim, shu hafta kuni smenasida ish kuni, `Attendance` yozuvi yo'q → bayram bo'lsa "bayram",
smena tugagan bo'lsa "kelmadi", aks holda "kutilmoqda". Bayramda kelgan xodim odatdagidek hisoblanadi.

Undiruvchining ofisdan tashqari kelishi tasdiqlanguncha "keldi" hisoblanadi (tasdiq holati alohida ko'rinadi);
tekshiruvchi rad etsa — "kelmadi".
"""

from dataclasses import dataclass
from datetime import date, datetime

from django.utils import timezone

from attendance.models import Attendance
from attendance.stats import worked_minutes_of
from organization.services import holiday_name, holidays_between

PRESENT = "present"
LATE = "late"
ABSENT = "absent"
WAITING = "waiting"
HOLIDAY = "holiday"
DAY_OFF = "day_off"
STATUSES = (PRESENT, LATE, ABSENT, WAITING, HOLIDAY, DAY_OFF)


@dataclass
class DailyRow:
    employee: object
    status: str
    expected_start: datetime | None
    expected_end: datetime | None
    attendance: Attendance | None
    holiday: str | None = None

    @property
    def worked_minutes(self) -> int | None:
        return worked_minutes_of(self.attendance) if self.attendance else None


def prepare_employees(employees) -> list:
    """Faol xodimlar smena kunlari bilan (har kun uchun qayta so'rov bo'lmasligi uchun)."""
    return list(
        employees.filter(is_active=True).select_related("user", "branch", "shift").prefetch_related("shift__days")
    )


def day_row(employee, day: date, record: Attendance | None, holiday: str | None, now: datetime) -> DailyRow:
    """Bitta xodimning shu kungi holati. `employee` — `prepare_employees()` dan."""
    tz = timezone.get_current_timezone()
    shift_day = next((d for d in employee.shift.days.all() if d.weekday == day.weekday()), None)
    start = datetime.combine(day, shift_day.start_time, tz) if shift_day else None
    end = datetime.combine(day, shift_day.end_time, tz) if shift_day else None
    if record and record.check_in_at and record.check_in_rejected:
        status = ABSENT
        start, end = record.expected_start, record.expected_end
    elif record and record.check_in_at:
        status = LATE if record.check_in_status == Attendance.CheckInStatus.LATE else PRESENT
        start, end = record.expected_start, record.expected_end
    elif record and record.status == Attendance.Status.ABSENT:
        status = ABSENT
    elif shift_day is None:
        status = DAY_OFF
    elif holiday:
        status = HOLIDAY
    else:
        status = ABSENT if now > end else WAITING
    return DailyRow(employee, status, start, end, record, holiday)


def daily_rows(employees, day: date, now: datetime | None = None) -> list[DailyRow]:
    now = now or timezone.now()
    employees = prepare_employees(employees)
    records = {a.employee_id: a for a in Attendance.objects.filter(employee__in=employees, date=day)}
    holidays = holidays_between(day, day).get(day, {})

    rows = [
        day_row(employee, day, records.get(employee.pk), holiday_name(holidays, employee.branch_id), now)
        for employee in employees
    ]
    order = {LATE: 0, ABSENT: 1, WAITING: 2, PRESENT: 3, HOLIDAY: 4, DAY_OFF: 5}
    rows.sort(key=lambda r: (order[r.status], r.employee.user.last_name, r.employee.user.first_name))
    return rows


def summary(rows: list[DailyRow]) -> dict:
    counts = {status: 0 for status in STATUSES}
    for row in rows:
        counts[row.status] += 1
    scheduled = len(rows) - counts[DAY_OFF] - counts[HOLIDAY]
    return {
        "employees": len(rows),
        "scheduled": scheduled,
        "came": counts[PRESENT] + counts[LATE],
        "on_time": counts[PRESENT],
        "late": counts[LATE],
        "absent": counts[ABSENT],
        "waiting": counts[WAITING],
        "holiday": counts[HOLIDAY],
        "day_off": counts[DAY_OFF],
        "checked_out": sum(1 for r in rows if r.attendance and r.attendance.check_out_at),
        "pending_review": sum(1 for r in rows if r.attendance and _has_pending_review(r.attendance)),
    }


def _has_pending_review(record: Attendance) -> bool:
    return Attendance.ReviewStatus.PENDING in (record.check_in_review, record.check_out_review)
