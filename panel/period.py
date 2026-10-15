"""Davr bo'yicha davomat statistikasi (panel "Hisobot" sahifasi).

Har kun uchun holat kunlik jadval bilan bir xil aniqlanadi (`daily.day_row`) — "kelmadi" va "bayram" mos chiqadi.
Faqat faol xodimlar hisobga olinadi; kelajakdagi kunlar va hali tugamagan bugungi smena ("kutilmoqda") sanalmaydi.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from django.utils import timezone

from attendance.models import Attendance
from attendance.stats import worked_minutes_of
from organization.services import holiday_name, holidays_between

from .daily import ABSENT, HOLIDAY, LATE, PRESENT, day_row, prepare_employees

MAX_DAYS = 62


@dataclass
class Tally:
    work_days: int = 0
    came: int = 0
    on_time: int = 0
    late: int = 0
    late_minutes: int = 0
    early_leave: int = 0
    absent: int = 0
    holiday: int = 0
    worked_minutes: int = 0
    check_in_minutes: list[int] = field(default_factory=list)

    def add(self, other: "Tally") -> None:
        for name in ("work_days", "came", "on_time", "late", "late_minutes", "early_leave", "absent", "holiday"):
            setattr(self, name, getattr(self, name) + getattr(other, name))
        self.worked_minutes += other.worked_minutes
        self.check_in_minutes += other.check_in_minutes

    def as_dict(self) -> dict:
        average = round(sum(self.check_in_minutes) / len(self.check_in_minutes)) if self.check_in_minutes else None
        return {
            "work_days": self.work_days,
            "came": self.came,
            "on_time": self.on_time,
            "late": self.late,
            "late_minutes": self.late_minutes,
            "average_late_minutes": round(self.late_minutes / self.late) if self.late else 0,
            "average_check_in": f"{average // 60:02d}:{average % 60:02d}" if average is not None else None,
            "early_leave": self.early_leave,
            "absent": self.absent,
            "holiday": self.holiday,
            "worked_minutes": self.worked_minutes,
        }


def _count(tally: Tally, status: str, record: Attendance | None) -> None:
    if status in (PRESENT, LATE):
        tally.work_days += 1
        tally.came += 1
        local = timezone.localtime(record.check_in_at)
        tally.check_in_minutes.append(local.hour * 60 + local.minute)
        tally.worked_minutes += worked_minutes_of(record) or 0
        if record.check_out_status == Attendance.CheckOutStatus.EARLY_LEAVE:
            tally.early_leave += 1
        if status == LATE:
            tally.late += 1
            tally.late_minutes += record.late_minutes
        else:
            tally.on_time += 1
    elif status == ABSENT:
        tally.work_days += 1
        tally.absent += 1
    elif status == HOLIDAY:
        tally.holiday += 1


def period_stats(employees, date_from: date, date_to: date, now: datetime | None = None) -> dict:
    now = now or timezone.now()
    date_to = min(date_to, timezone.localdate(now))
    employees = prepare_employees(employees)
    records = {
        (a.employee_id, a.date): a
        for a in Attendance.objects.filter(employee__in=employees, date__gte=date_from, date__lte=date_to)
    }
    holidays = holidays_between(date_from, date_to)

    tallies = {employee.pk: Tally() for employee in employees}
    day = date_from
    while day <= date_to:
        day_holidays = holidays.get(day, {})
        for employee in employees:
            record = records.get((employee.pk, day))
            row = day_row(employee, day, record, holiday_name(day_holidays, employee.branch_id), now)
            _count(tallies[employee.pk], row.status, record)
        day += timedelta(days=1)

    totals = Tally()
    for tally in tallies.values():
        totals.add(tally)
    return {
        "date_from": date_from,
        "date_to": date_to,
        "employees_count": len(employees),
        "totals": totals.as_dict(),
        "employees": [{"employee": employee, **tallies[employee.pk].as_dict()} for employee in employees],
    }
