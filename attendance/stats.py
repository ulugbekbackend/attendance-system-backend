"""Xodimning oylik davomat ko'rsatkichlari (mobil ilovadagi oylik hisobot)."""

import calendar
from datetime import date

from .models import Attendance


def month_range(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def worked_minutes_of(record) -> int | None:
    """Kelish va ketish orasidagi vaqt (daqiqa); ketish qayd etilmagan yoki rad etilgan bo'lsa None."""
    if record.check_in_at is None or record.check_out_at is None or record.check_out_rejected:
        return None
    return max(0, int((record.check_out_at - record.check_in_at).total_seconds() // 60))


def monthly_stats(employee, year: int, month: int) -> dict:
    """Kelgan kunlar, o'z vaqtida / kechikish, ishlangan vaqt va intizom foizi.

    Intizom = o'z vaqtida kelgan kunlar / kelgan kunlar. Uzrli sabablar (ta'til, kasallik) hali hisobga olinmaydi.
    """
    date_from, date_to = month_range(year, month)
    # Tekshiruvchi rad etgan ofisdan tashqari kelish — kelmagan hisoblanadi.
    records = Attendance.objects.filter(
        employee=employee, date__gte=date_from, date__lte=date_to, check_in_at__isnull=False
    ).exclude(check_in_review=Attendance.ReviewStatus.REJECTED)
    days_present = on_time = late = late_minutes = worked_minutes = 0
    for record in records:
        days_present += 1
        if record.check_in_status == Attendance.CheckInStatus.LATE:
            late += 1
            late_minutes += record.late_minutes
        else:
            on_time += 1
        worked_minutes += worked_minutes_of(record) or 0
    return {
        "month": f"{year:04d}-{month:02d}",
        "date_from": date_from,
        "date_to": date_to,
        "days_present": days_present,
        "on_time": on_time,
        "late": late,
        "late_minutes": late_minutes,
        "worked_minutes": worked_minutes,
        "discipline_percent": round(on_time * 100 / days_present) if days_present else None,
    }
