import os
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError

from accounts.models import ConsentText
from attendance.models import Attendance, AttendanceAttempt
from faces.models import EMBEDDING_DIMENSIONS, FaceTemplate
from organization.models import Holiday, Shift, ShiftDay
from organization.services import deactivate_employee, open_enroll, reset_face

from .factories import BranchFactory, EmployeeFactory, ShiftFactory

pytestmark = pytest.mark.django_db
TZ = ZoneInfo("Asia/Tashkent")


def make_template(employee, with_photo=True):
    template = FaceTemplate(
        employee=employee, embedding=[0.1] * EMBEDDING_DIMENSIONS, model_name="buffalo_l", det_score=0.9
    )
    if with_photo:
        template.photo.save("x.jpg", ContentFile(b"fake-jpeg"), save=False)
    template.save()
    return template


def make_attendance(employee, day=date(2026, 10, 14)):
    return Attendance.objects.create(
        employee=employee,
        date=day,
        expected_start=datetime.combine(day, time(9), TZ),
        expected_end=datetime.combine(day, time(18), TZ),
        check_in_at=datetime.combine(day, time(9, 25), TZ),
        check_in_status=Attendance.CheckInStatus.LATE,
        late_minutes=25,
    )


# --- Smenalar ---


def test_seed_shifts_creates_two_shifts_and_is_idempotent():
    call_command("seed_shifts")
    call_command("seed_shifts")

    assert set(Shift.objects.values_list("name", flat=True)) == {"9:00-17:00", "9:00-18:00"}
    short = Shift.objects.get(name="9:00-17:00")
    assert short.days.count() == 6
    assert not short.days.filter(weekday=ShiftDay.Weekday.SUNDAY).exists()
    saturday = short.days.get(weekday=ShiftDay.Weekday.SATURDAY)
    assert (saturday.start_time, saturday.end_time) == (time(9), time(15))
    assert short.days.get(weekday=ShiftDay.Weekday.MONDAY).end_time == time(17)


def test_shift_day_end_must_be_after_start():
    shift = ShiftFactory(days={})
    day = ShiftDay(shift=shift, weekday=0, start_time=time(18), end_time=time(9))

    with pytest.raises(ValidationError):
        day.full_clean()
    with pytest.raises(IntegrityError), transaction.atomic():
        day.save()


def test_shift_day_weekday_unique_per_shift():
    shift = ShiftFactory()  # dushanba allaqachon bor

    with pytest.raises(IntegrityError), transaction.atomic():
        ShiftDay.objects.create(shift=shift, weekday=0, start_time=time(8), end_time=time(17))


# --- Rozilik matni ---


def test_only_one_consent_text_can_be_active():
    ConsentText.objects.create(version=1, text="v1", is_active=True)

    with pytest.raises(IntegrityError), transaction.atomic():
        ConsentText.objects.create(version=2, text="v2", is_active=True)

    ConsentText.objects.create(version=3, text="v3", is_active=False)


# --- Davomat ---


def test_holiday_unique_per_date_common_and_branch():
    branch = BranchFactory()
    day = date(2026, 9, 1)
    Holiday.objects.create(date=day, name="Mustaqillik kuni")
    Holiday.objects.create(date=day, name="Filial bayrami", branch=branch)  # umumiy bilan bir kunda — mumkin
    with pytest.raises(IntegrityError), transaction.atomic():
        Holiday.objects.create(date=day, name="Takror")
    with pytest.raises(IntegrityError), transaction.atomic():
        Holiday.objects.create(date=day, name="Takror", branch=branch)


def test_attendance_unique_per_employee_and_date():
    employee = EmployeeFactory()
    make_attendance(employee)

    with pytest.raises(IntegrityError), transaction.atomic():
        make_attendance(employee)


def test_absent_attendance_allows_empty_check_in():
    employee = EmployeeFactory()
    day = date(2026, 10, 14)

    record = Attendance.objects.create(
        employee=employee,
        date=day,
        expected_start=datetime.combine(day, time(9), TZ),
        expected_end=datetime.combine(day, time(18), TZ),
        status=Attendance.Status.ABSENT,
    )

    assert record.check_in_at is None
    assert record.late_minutes == record.early_leave_minutes == record.overtime_minutes == 0


def test_employee_with_attendance_history_cannot_be_deleted():
    employee = EmployeeFactory()
    make_attendance(employee)
    AttendanceAttempt.objects.create(employee=employee, kind="check_in", success=True, reason="ok")

    with pytest.raises(ProtectedError):
        employee.delete()


# --- Servislar ---


def test_deactivate_employee_removes_face_data_and_keeps_history(django_capture_on_commit_callbacks):
    employee = EmployeeFactory(can_enroll=True)
    template = make_template(employee)
    photo_path = template.photo.path
    make_attendance(employee)

    with django_capture_on_commit_callbacks(execute=True):
        deactivate_employee(employee)

    employee.refresh_from_db()
    assert employee.is_active is False
    assert employee.can_enroll is False
    assert employee.user.is_active is False
    assert not FaceTemplate.objects.filter(employee=employee).exists()
    assert Attendance.objects.filter(employee=employee).count() == 1
    assert not os.path.exists(photo_path)


def test_reset_face_deletes_templates_and_opens_enroll(django_capture_on_commit_callbacks):
    employee = EmployeeFactory(can_enroll=False)
    make_template(employee)
    make_template(employee, with_photo=False)

    with django_capture_on_commit_callbacks(execute=True):
        reset_face(employee)

    employee.refresh_from_db()
    assert employee.can_enroll is True
    assert employee.face_templates.count() == 0


def test_open_enroll():
    employee = EmployeeFactory(can_enroll=False)

    open_enroll(employee)

    employee.refresh_from_db()
    assert employee.can_enroll is True


def test_upload_paths_do_not_reveal_employee():
    employee = EmployeeFactory()
    template = make_template(employee)

    assert template.photo.name.startswith("faces/")
    assert employee.user.username not in template.photo.name


def test_createsuperuser_gets_admin_role():
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.create_superuser("998900000001", password="Kuchli-parol-2026")

    assert user.role == "admin"
