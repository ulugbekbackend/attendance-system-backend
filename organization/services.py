from collections import defaultdict
from datetime import date

from django.db import transaction

from faces.services import delete_face_data

from .models import Holiday


@transaction.atomic
def deactivate_employee(employee) -> None:
    """Xodimni "o'chirish": bazadan o'chirilmaydi, faqat faolsizlantiriladi.

    Davomat tarixi qoladi; biometrik ma'lumot (yuz shablonlari, enroll rasmlari) darhol o'chiriladi.
    """
    employee.is_active = False
    employee.can_enroll = False
    employee.save(update_fields=["is_active", "can_enroll"])
    employee.user.is_active = False
    employee.user.save(update_fields=["is_active"])
    delete_face_data(employee)


@transaction.atomic
def reset_face(employee) -> None:
    """Yuzni qayta o'rnatish: eski shablonlar o'chadi, xodim qayta enroll qila oladi."""
    delete_face_data(employee)
    employee.can_enroll = True
    employee.save(update_fields=["can_enroll"])


@transaction.atomic
def activate_employee(employee) -> None:
    """Deaktiv xodimni qayta faollashtirish. Yuz ma'lumoti deaktivda o'chgan — ro'yxat qayta ochiladi."""
    employee.is_active = True
    employee.can_enroll = not employee.face_templates.exists()
    employee.save(update_fields=["is_active", "can_enroll"])
    employee.user.is_active = True
    employee.user.save(update_fields=["is_active"])


def open_enroll(employee) -> None:
    employee.can_enroll = True
    employee.save(update_fields=["can_enroll"])


def close_enroll(employee) -> None:
    """Adashib ochilgan yuz ro'yxatini yopish (mavjud shablonlarga tegmaydi)."""
    employee.can_enroll = False
    employee.save(update_fields=["can_enroll"])


def holidays_between(date_from: date, date_to: date) -> dict[date, dict[int | None, str]]:
    """Davrdagi bayramlar: {sana: {filial_id yoki None (umumiy): nomi}} — bitta so'rov."""
    result: dict[date, dict[int | None, str]] = defaultdict(dict)
    for holiday in Holiday.objects.filter(date__gte=date_from, date__lte=date_to):
        result[holiday.date][holiday.branch_id] = holiday.name
    return result


def holiday_name(day_holidays: dict[int | None, str], branch_id: int) -> str | None:
    """Filialga xos bayram umumiysidan ustun."""
    return day_holidays.get(branch_id) or day_holidays.get(None)
