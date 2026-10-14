import os
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
import time_machine
from django.core.files.base import ContentFile
from django.core.management import call_command

from attendance.models import Attendance, AttendanceAttempt
from attendance.services import Location
from faces.models import FaceTemplate
from faces.services import enroll_employee

from .conftest import PERSON_A, PERSON_B, VECTORS
from .factories import EmployeeFactory

pytestmark = pytest.mark.django_db
TZ = ZoneInfo("Asia/Tashkent")
OFFICE = Location(lat=41.311081, lng=69.240562, accuracy=10, is_mock=False)
HOME = Location(lat=41.35, lng=69.30, accuracy=10, is_mock=False)


@pytest.fixture
def employee(face_service):
    return EmployeeFactory(consent_given_at=datetime(2026, 10, 12, 8, tzinfo=TZ), can_enroll=True)


# --- Enroll ---


def test_enroll_success(employee, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        result = enroll_employee(employee, [PERSON_A] * 3, OFFICE)

    assert result.success, result.reason
    employee.refresh_from_db()
    assert employee.can_enroll is False
    templates = FaceTemplate.objects.filter(employee=employee)
    assert templates.count() == 3
    assert all(t.photo and t.model_name == "buffalo_l" for t in templates)
    attempt = AttendanceAttempt.objects.get(employee=employee)
    assert (attempt.kind, attempt.success, attempt.reason) == ("enroll", True, "ok")


def test_re_enroll_replaces_old_templates(employee, django_capture_on_commit_callbacks):
    FaceTemplate.objects.create(employee=employee, embedding=VECTORS[PERSON_B], model_name="buffalo_l", det_score=0.9)

    with django_capture_on_commit_callbacks(execute=True):
        enroll_employee(employee, [PERSON_A] * 3, OFFICE)

    vectors = {tuple(t.embedding) for t in FaceTemplate.objects.filter(employee=employee)}
    assert vectors == {tuple(VECTORS[PERSON_A])}


def test_enroll_at_home_is_rejected(employee):
    # Uyda boshqa odam yuzini yozdirib bo'lmasin — enroll faqat filial radiusida.
    result = enroll_employee(employee, [PERSON_A] * 3, HOME)

    assert result.reason == "out_of_range"
    assert not FaceTemplate.objects.filter(employee=employee).exists()
    employee.refresh_from_db()
    assert employee.can_enroll is True


def test_enroll_with_different_people_is_rejected(employee):
    result = enroll_employee(employee, [PERSON_A, PERSON_A, PERSON_B], OFFICE)

    assert result.reason == "enroll_inconsistent"
    assert not FaceTemplate.objects.exists()
    attempt = AttendanceAttempt.objects.get(employee=employee)
    assert attempt.photo  # dalil saqlanadi


def test_enroll_low_quality_photo(employee, face_service):
    face_service.det_score = 0.5

    assert enroll_employee(employee, [PERSON_A] * 3, OFFICE).reason == "low_quality"


def test_enroll_not_allowed(employee):
    employee.can_enroll = False

    assert enroll_employee(employee, [PERSON_A] * 3, OFFICE).reason == "enroll_not_allowed"


def test_enroll_requires_consent(employee):
    employee.consent_given_at = None

    assert enroll_employee(employee, [PERSON_A] * 3, OFFICE).reason == "no_consent"


def test_enroll_face_rejection(employee, face_service):
    face_service.reject_code = "no_face"

    assert enroll_employee(employee, [PERSON_A] * 3, OFFICE).reason == "no_face"


@pytest.mark.parametrize("count", [2, 6])
def test_enroll_photo_count(employee, count):
    with pytest.raises(ValueError):
        enroll_employee(employee, [PERSON_A] * count, OFFICE)


# --- Eski rasmlarni o'chirish ---


def make_attendance_with_photo(employee, day):
    record = Attendance(
        employee=employee,
        date=day,
        expected_start=datetime.combine(day, time(9), TZ),
        expected_end=datetime.combine(day, time(18), TZ),
        check_in_at=datetime.combine(day, time(9), TZ),
    )
    record.check_in_photo.save("x.jpg", ContentFile(b"jpeg"), save=False)
    record.save()
    return record


def test_purge_old_photos_keeps_recent(employee):
    now = datetime(2026, 11, 20, 12, tzinfo=TZ)
    old = make_attendance_with_photo(employee, date(2026, 10, 12))  # 39 kun oldin
    recent = make_attendance_with_photo(employee, date(2026, 11, 10))  # 10 kun oldin
    old_path = old.check_in_photo.path
    with time_machine.travel(now - timedelta(days=31), tick=False):
        old_attempt = AttendanceAttempt(employee=employee, kind="check_in", success=False, reason="face_mismatch")
        old_attempt.photo.save("y.jpg", ContentFile(b"jpeg"))

    with time_machine.travel(now, tick=False):
        call_command("purge_old_photos")

    old.refresh_from_db()
    recent.refresh_from_db()
    old_attempt.refresh_from_db()
    assert not old.check_in_photo
    assert not os.path.exists(old_path)
    assert recent.check_in_photo
    assert not old_attempt.photo
    # Yozuvning o'zi (tarix) qoladi.
    assert Attendance.objects.filter(pk=old.pk).exists()


def test_purge_dry_run_deletes_nothing(employee):
    old = make_attendance_with_photo(employee, date(2026, 1, 5))

    call_command("purge_old_photos", "--dry-run")

    old.refresh_from_db()
    assert old.check_in_photo
