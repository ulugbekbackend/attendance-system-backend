from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
import time_machine
from django.db.models import QuerySet

from attendance.models import Attendance, AttendanceAttempt
from attendance.nonce import issue_challenge
from attendance.services import Location, Submission, perform_check_in, perform_check_out
from faces.models import FaceTemplate

from .conftest import PERSON_A, PERSON_B, VECTORS
from .factories import EmployeeFactory, ShiftFactory

pytestmark = pytest.mark.django_db
TZ = ZoneInfo("Asia/Tashkent")
MONDAY = date(2026, 10, 12)
SATURDAY = date(2026, 10, 17)
SUNDAY = date(2026, 10, 18)

OFFICE = Location(lat=41.311081, lng=69.240562, accuracy=10, is_mock=False)


def at(day, hour, minute=0, second=0):
    return datetime.combine(day, time(hour, minute, second), TZ)


def enroll(employee, vector=None):
    FaceTemplate.objects.create(
        employee=employee, embedding=vector or VECTORS[PERSON_A], model_name="buffalo_l", det_score=0.9
    )


@pytest.fixture
def employee(face_service):
    employee = EmployeeFactory(consent_given_at=at(MONDAY, 8), consent_version=1)
    enroll(employee)
    return employee


def submit(employee, photo=PERSON_A, location=OFFICE, nonce="auto", challenge=None):
    if nonce == "auto":
        issued = issue_challenge(employee)
        nonce, challenge = issued.nonce, challenge or issued.action
    return Submission(photo=photo, location=location, nonce=nonce, challenge=challenge)


def check_in(employee, moment, **kwargs):
    with time_machine.travel(moment, tick=False):
        return perform_check_in(employee, submit(employee, **kwargs))


def check_out(employee, moment, **kwargs):
    with time_machine.travel(moment, tick=False):
        return perform_check_out(employee, submit(employee, **kwargs))


# --- Muvaffaqiyatli check-in va status ---


def test_check_in_on_time(employee):
    result = check_in(employee, at(MONDAY, 8, 55))

    assert result.success, result.reason
    record = result.attendance
    assert record.date == MONDAY
    assert record.check_in_status == "on_time"
    assert record.late_minutes == 0
    assert record.expected_start == at(MONDAY, 9)
    assert record.expected_end == at(MONDAY, 18)
    assert record.check_in_photo
    assert record.check_in_distance_m == pytest.approx(0, abs=1)
    assert record.check_in_score == pytest.approx(1.0)


def test_check_in_within_grace_is_on_time(employee):
    # 9:00 + grace 10 daqiqa: aynan 9:10:00 hali o'z vaqtida.
    result = check_in(employee, at(MONDAY, 9, 10))

    assert result.attendance.check_in_status == "on_time"
    assert result.attendance.late_minutes == 0


def test_late_minutes_counted_from_shift_start(employee):
    # Qaror: kechikish ish boshlanishidan — 9:25 da keldi → 25 daqiqa (15 emas).
    result = check_in(employee, at(MONDAY, 9, 25))

    assert result.attendance.check_in_status == "late"
    assert result.attendance.late_minutes == 25


def test_just_after_grace_is_late(employee):
    result = check_in(employee, at(MONDAY, 9, 10, 1))

    assert result.attendance.check_in_status == "late"
    assert result.attendance.late_minutes == 10


def test_server_time_is_used(employee):
    # Ilova vaqt yubormaydi; yozuv faqat server "hozir"iga qarab tushadi.
    result = check_in(employee, at(MONDAY, 9, 40))

    assert result.attendance.check_in_at == at(MONDAY, 9, 40)
    assert result.attendance.late_minutes == 40


# --- Check-out ---


def test_check_out_status_depends_on_own_shift(face_service):
    short = EmployeeFactory(
        consent_given_at=at(MONDAY, 8),
        shift=ShiftFactory(days={d: (time(9), time(17)) for d in range(5)}),
    )
    long = EmployeeFactory(consent_given_at=at(MONDAY, 8))  # 9-18
    for emp in (short, long):
        enroll(emp)
        check_in(emp, at(MONDAY, 9))

    short_out = check_out(short, at(MONDAY, 17, 5)).attendance
    long_out = check_out(long, at(MONDAY, 17, 5)).attendance

    assert (short_out.check_out_status, short_out.overtime_minutes, short_out.early_leave_minutes) == ("normal", 5, 0)
    assert (long_out.check_out_status, long_out.early_leave_minutes, long_out.overtime_minutes) == (
        "early_leave",
        55,
        0,
    )


def test_saturday_short_day(employee):
    check_in(employee, at(SATURDAY, 9))

    result = check_out(employee, at(SATURDAY, 15))

    assert result.attendance.check_out_status == "normal"
    assert result.attendance.expected_end == at(SATURDAY, 15)


def test_repeated_check_out_keeps_last(employee):
    check_in(employee, at(MONDAY, 9))
    check_out(employee, at(MONDAY, 17))

    result = check_out(employee, at(MONDAY, 18, 30))

    record = Attendance.objects.get(pk=result.attendance.pk)
    assert record.check_out_at == at(MONDAY, 18, 30)
    assert (record.check_out_status, record.early_leave_minutes, record.overtime_minutes) == ("normal", 0, 30)
    assert AttendanceAttempt.objects.filter(employee=employee, kind="check_out", success=True).count() == 2


def test_check_out_uses_snapshot_even_if_shift_changed(employee):
    check_in(employee, at(MONDAY, 9))
    employee.shift.days.filter(weekday=0).update(end_time=time(20))

    result = check_out(employee, at(MONDAY, 18))

    assert result.attendance.check_out_status == "normal"


# --- Rad etish sabablari ---


@pytest.mark.parametrize(
    ("moment", "reason"),
    [
        (at(SUNDAY, 10), "not_work_day"),
        (at(MONDAY, 6, 59), "outside_shift_window"),  # 9:00 - 120 daqiqa = 7:00
        (at(MONDAY, 18, 1), "outside_shift_window"),
    ],
)
def test_check_in_time_rejections(employee, moment, reason):
    result = check_in(employee, moment)

    assert (result.success, result.reason) == (False, reason)


def test_outside_window_message_has_times(employee):
    result = check_in(employee, at(MONDAY, 6, 0))

    assert "07:00" in result.message
    assert "18:00" in result.message


def test_check_in_twice_is_already_done(employee):
    check_in(employee, at(MONDAY, 9))

    assert check_in(employee, at(MONDAY, 9, 5)).reason == "already_done"


def test_parallel_check_in_race_returns_already_done(employee, monkeypatch):
    check_in(employee, at(MONDAY, 9))
    # Ikkinchi so'rov "hali yozuv yo'q" deb o'ylab qoldi — DB UniqueConstraint ushlaydi.
    monkeypatch.setattr(QuerySet, "exists", lambda self: False)

    result = check_in(employee, at(MONDAY, 9, 0, 1))

    assert result.reason == "already_done"
    assert Attendance.objects.filter(employee=employee).count() == 1


def test_check_out_without_check_in(employee):
    assert check_out(employee, at(MONDAY, 18)).reason == "not_checked_in"


def test_check_out_closing_time(employee):
    check_in(employee, at(MONDAY, 9))

    # 18:00 + 240 daqiqa = 22:00
    assert check_out(employee, at(MONDAY, 22, 1)).reason == "outside_shift_window"
    assert check_out(employee, at(MONDAY, 22, 0)).success


def test_inactive_and_no_consent(employee):
    employee.is_active = False
    assert check_in(employee, at(MONDAY, 9)).reason == "inactive_employee"

    employee.is_active = True
    employee.consent_given_at = None
    assert check_in(employee, at(MONDAY, 9)).reason == "no_consent"


@pytest.mark.parametrize(
    ("location", "reason"),
    [
        (Location(41.311081, 69.240562, 10, is_mock=True), "mock_location"),
        (Location(41.311081, 69.240562, 51, is_mock=False), "low_accuracy"),
        (Location(41.311081, 69.240562, None, is_mock=False), "low_accuracy"),
        (Location(41.313, 69.240562, 10, is_mock=False), "out_of_range"),
    ],
)
def test_location_rejections(employee, location, reason):
    assert check_in(employee, at(MONDAY, 9), location=location).reason == reason


def test_out_of_range_message_has_distance(employee):
    result = check_in(employee, at(MONDAY, 9), location=Location(41.313, 69.240562, 10, False))

    assert result.details == {"distance_m": 213, "radius_m": 100}
    assert result.message == "Ofisdan 213 m uzoqdasiz (ruxsat etilgan: 100 m)."


def test_face_mismatch(employee):
    result = check_in(employee, at(MONDAY, 9), photo=PERSON_B)

    assert result.reason == "face_mismatch"
    assert not Attendance.objects.exists()


def test_not_enrolled(employee):
    employee.face_templates.all().delete()

    assert check_in(employee, at(MONDAY, 9)).reason == "not_enrolled"


def test_templates_of_other_model_are_ignored(employee):
    employee.face_templates.update(model_name="old_model")

    assert check_in(employee, at(MONDAY, 9)).reason == "not_enrolled"


@pytest.mark.parametrize("code", ["no_face", "multiple_faces", "face_too_small", "invalid_image", "image_too_large"])
def test_face_service_rejections(employee, face_service, code):
    face_service.reject_code = code

    assert check_in(employee, at(MONDAY, 9)).reason == code


def test_face_service_down(employee, face_service):
    face_service.error = True

    assert check_in(employee, at(MONDAY, 9)).reason == "face_service_error"


# --- Nonce (eski so'rovni qayta yuborishdan himoya) ---


def test_missing_nonce(employee):
    assert check_in(employee, at(MONDAY, 9), nonce=None).reason == "invalid_nonce"


def test_nonce_cannot_be_reused(employee):
    with time_machine.travel(at(MONDAY, 9), tick=False):
        issued = issue_challenge(employee)
        first = perform_check_in(employee, submit(employee, nonce=issued.nonce, challenge=issued.action))
    second = check_out(employee, at(MONDAY, 18), nonce=issued.nonce, challenge=issued.action)

    assert first.success
    assert second.reason == "invalid_nonce"


def test_nonce_of_other_employee_is_invalid(employee):
    other = EmployeeFactory()

    issued = issue_challenge(other)

    assert check_in(employee, at(MONDAY, 9), nonce=issued.nonce, challenge=issued.action).reason == "invalid_nonce"


def test_nonce_checked_before_face_service(employee, face_service):
    check_in(employee, at(MONDAY, 9), nonce="forged")

    assert face_service.calls == 0


def test_nonce_expires_after_90_seconds(employee):
    with time_machine.travel(at(MONDAY, 9), tick=False):
        issued = issue_challenge(employee)
    with time_machine.travel(at(MONDAY, 9) + timedelta(seconds=91), tick=False):
        result = perform_check_in(employee, submit(employee, nonce=issued.nonce, challenge=issued.action))

    assert result.reason == "invalid_nonce"


# --- Tasodifiy harakat (liveness challenge) ---


def test_challenge_is_random_action():
    from attendance.nonce import CHALLENGES

    employee = EmployeeFactory()
    actions = {issue_challenge(employee).action for _ in range(60)}

    assert actions == set(CHALLENGES)


@pytest.mark.parametrize("wrong", ["turn_left", None, ""])
def test_wrong_or_missing_challenge_is_rejected(employee, wrong):
    with time_machine.travel(at(MONDAY, 9), tick=False):
        issued = issue_challenge(employee)
        action = wrong if wrong != "turn_left" else ("turn_right" if issued.action == "turn_left" else "turn_left")
        result = perform_check_in(employee, submit(employee, nonce=issued.nonce, challenge=action))
        # Nonce ishlatildi — to'g'ri harakat bilan ham qayta yuborib bo'lmaydi.
        again = perform_check_in(employee, submit(employee, nonce=issued.nonce, challenge=issued.action))

    assert result.reason == "invalid_nonce"
    assert again.reason == "invalid_nonce"


# --- Urinishlar logi ---


def test_attempts_logged_with_photo_only_on_failure(employee):
    check_in(employee, at(MONDAY, 9), photo=PERSON_B)
    check_in(employee, at(MONDAY, 9, 1))

    failed, ok = AttendanceAttempt.objects.order_by("created_at", "pk")
    assert (failed.success, failed.reason, bool(failed.photo)) == (False, "face_mismatch", True)
    assert failed.score == pytest.approx(0.0)
    assert (ok.success, ok.reason, bool(ok.photo)) == (True, "ok", False)
    assert ok.distance_m == pytest.approx(0, abs=1)
    assert (ok.lat, ok.accuracy) == (OFFICE.lat, OFFICE.accuracy)
