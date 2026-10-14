from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest
import time_machine
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from accounts.models import ConsentText
from attendance.models import Attendance, AttendanceAttempt
from faces.models import FaceTemplate

from .conftest import PERSON_A, PERSON_B, VECTORS
from .factories import BranchFactory, EmployeeFactory, UserFactory

pytestmark = pytest.mark.django_db
TZ = ZoneInfo("Asia/Tashkent")
MONDAY = date(2026, 10, 12)
PASSWORD = "test-pass-12345"
OFFICE = {"lat": "41.311081", "lng": "69.240562", "accuracy": "10", "is_mock": "false"}


def at(day, hour, minute=0):
    return datetime.combine(day, time(hour, minute), TZ)


def photo(data=PERSON_A, name="selfie.jpg"):
    return SimpleUploadedFile(name, data, content_type="image/jpeg")


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def employee(face_service):
    employee = EmployeeFactory(
        user=UserFactory(username="998901234567"), consent_given_at=at(MONDAY, 8), consent_version=1
    )
    FaceTemplate.objects.create(employee=employee, embedding=VECTORS[PERSON_A], model_name="buffalo_l", det_score=0.9)
    return employee


@pytest.fixture
def auth(api, employee):
    api.force_authenticate(employee.user)
    return api


def check(api, action, data=None, image=PERSON_A):
    issued = api.post("/api/v1/attendance/challenge/").json()
    payload = {
        **OFFICE,
        "nonce": issued["nonce"],
        "challenge": issued["challenge"],
        "photo": photo(image),
        **(data or {}),
    }
    return api.post(f"/api/v1/attendance/{action}/", payload, format="multipart")


# --- Auth ---


@pytest.mark.parametrize("phone", ["998901234567", "+998 90 123-45-67", "90 123 45 67"])
def test_login_normalizes_phone(api, employee, phone):
    response = api.post("/api/v1/auth/login/", {"phone": phone, "password": PASSWORD}, format="json")

    assert response.status_code == 200
    assert set(response.json()) == {"access", "refresh"}


def test_login_wrong_password(api, employee):
    response = api.post("/api/v1/auth/login/", {"phone": "998901234567", "password": "x"}, format="json")

    assert response.status_code == 401
    assert response.json()["code"] == "invalid_credentials"


def test_login_inactive_user(api, employee):
    employee.user.is_active = False
    employee.user.save()

    response = api.post("/api/v1/auth/login/", {"phone": "998901234567", "password": PASSWORD}, format="json")

    assert response.json()["code"] == "invalid_credentials"


def test_login_throttled_after_5_attempts(api, employee):
    for _ in range(5):
        api.post("/api/v1/auth/login/", {"phone": "998901234567", "password": "x"}, format="json")

    response = api.post("/api/v1/auth/login/", {"phone": "998901234567", "password": PASSWORD}, format="json")

    assert response.status_code == 429
    body = response.json()
    assert body["code"] == "throttled"
    assert body["details"]["wait"] > 0


def test_token_flow_refresh_and_logout(api, employee):
    tokens = api.post("/api/v1/auth/login/", {"phone": "998901234567", "password": PASSWORD}, format="json").json()

    refreshed = api.post("/api/v1/auth/refresh/", {"refresh": tokens["refresh"]}, format="json")
    assert refreshed.status_code == 200
    # Rotation: eski refresh endi ishlamaydi.
    assert api.post("/api/v1/auth/refresh/", {"refresh": tokens["refresh"]}, format="json").status_code == 401

    new_refresh = refreshed.json()["refresh"]
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {refreshed.json()['access']}")
    assert api.post("/api/v1/auth/logout/", {"refresh": new_refresh}, format="json").status_code == 204
    assert api.post("/api/v1/auth/refresh/", {"refresh": new_refresh}, format="json").status_code == 401


def test_unauthenticated_error_format(api):
    response = api.get("/api/v1/me/")

    assert response.status_code == 401
    assert response.json() == {"code": "not_authenticated", "message": "Tizimga kiring.", "details": {}}


# --- Me / rozilik ---


def test_me(auth, employee):
    with time_machine.travel(at(MONDAY, 8, 30), tick=False):
        body = auth.get("/api/v1/me/").json()

    assert body["server_time"].startswith("2026-10-12T08:30:00")
    assert body["phone"] == "998901234567"
    assert body["branch"]["radius_m"] == 100
    assert body["today_shift"]["start"].startswith("2026-10-12T09:00:00")
    assert len(body["shift"]["days"]) == 6
    assert (body["is_enrolled"], body["has_consent"], body["consent_version"]) == (True, True, 1)


def test_me_for_user_without_employee(api):
    api.force_authenticate(UserFactory(role="manager"))

    response = api.get("/api/v1/me/")

    assert response.status_code == 403
    assert response.json()["code"] == "not_employee"


def test_consent_flow(auth, employee, django_capture_on_commit_callbacks):
    ConsentText.objects.create(version=2, text="Roziman matni", is_active=True)

    assert auth.get("/api/v1/consent/").json() == {"version": 2, "text": "Roziman matni"}
    mismatch = auth.post("/api/v1/me/consent/", {"version": 1}, format="json")
    assert mismatch.json()["code"] == "consent_version_mismatch"
    assert auth.post("/api/v1/me/consent/", {"version": 2}, format="json").status_code == 204
    employee.refresh_from_db()
    assert employee.consent_version == 2

    with django_capture_on_commit_callbacks(execute=True):
        assert auth.delete("/api/v1/me/consent/").status_code == 204

    employee.refresh_from_db()
    assert employee.consent_given_at is None
    assert not employee.face_templates.exists()


# --- Enroll ---


def test_enroll_endpoint(auth, employee):
    employee.can_enroll = True
    employee.save()
    files = [photo(PERSON_A, f"{i}.jpg") for i in range(3)]

    response = auth.post("/api/v1/faces/enroll/", {**OFFICE, "photos": files}, format="multipart")

    assert response.status_code == 204, response.json()
    employee.refresh_from_db()
    assert employee.can_enroll is False


def test_enroll_requires_3_photos(auth, employee):
    response = auth.post("/api/v1/faces/enroll/", {**OFFICE, "photos": [photo()]}, format="multipart")

    assert response.status_code == 400
    assert response.json()["code"] == "validation_error"


def test_enroll_rejection_is_422(auth, employee):
    files = [photo(PERSON_A, f"{i}.jpg") for i in range(3)]

    response = auth.post("/api/v1/faces/enroll/", {**OFFICE, "photos": files}, format="multipart")

    assert response.status_code == 422
    assert response.json()["code"] == "enroll_not_allowed"


# --- Check-in / check-out ---


def test_check_in_and_out_flow(auth, employee):
    with time_machine.travel(at(MONDAY, 9, 25), tick=False):
        response = check(auth, "check-in")
    assert response.status_code == 200, response.json()
    body = response.json()
    assert body["code"] == "ok"
    assert (body["attendance"]["check_in_status"], body["attendance"]["late_minutes"]) == ("late", 25)

    with time_machine.travel(at(MONDAY, 18, 10), tick=False):
        out = check(auth, "check-out").json()["attendance"]
    assert (out["check_out_status"], out["overtime_minutes"]) == ("normal", 10)


def test_client_sent_time_is_ignored(auth, employee):
    # Telefon soatini surib, "8:00 da keldim" deb yuborish hech narsani o'zgartirmaydi.
    fake = {"check_in_at": "2026-10-12T08:00:00+05:00", "date": "2026-10-11", "server_time": "2026-10-12T08:00"}
    with time_machine.travel(at(MONDAY, 9, 40), tick=False):
        body = check(auth, "check-in", data=fake).json()

    assert body["attendance"]["check_in_at"].startswith("2026-10-12T09:40:00")
    assert body["attendance"]["date"] == "2026-10-12"
    assert body["attendance"]["late_minutes"] == 40


def test_rejection_format(auth, employee):
    with time_machine.travel(at(MONDAY, 9), tick=False):
        response = check(auth, "check-in", data={"lat": "41.313"})

    assert response.status_code == 422
    assert response.json() == {
        "code": "out_of_range",
        "message": "Ofisdan 213 m uzoqdasiz (ruxsat etilgan: 100 m).",
        "details": {"distance_m": 213, "radius_m": 100},
    }


def test_check_in_without_nonce_is_validation_error(auth, employee):
    response = auth.post("/api/v1/attendance/check-in/", {**OFFICE, "photo": photo()}, format="multipart")

    assert response.status_code == 400
    assert "nonce" in response.json()["details"]


def test_check_in_rejects_non_image(auth, employee):
    nonce = auth.post("/api/v1/attendance/challenge/").json()["nonce"]
    bad = SimpleUploadedFile("x.jpg", b"not an image", content_type="image/jpeg")

    response = auth.post("/api/v1/attendance/check-in/", {**OFFICE, "nonce": nonce, "photo": bad}, format="multipart")

    assert response.status_code == 400
    assert "photo" in response.json()["details"]


def test_check_in_throttled(auth, employee):
    with time_machine.travel(at(MONDAY, 9), tick=True):
        codes = [check(auth, "check-in", image=PERSON_B).status_code for _ in range(6)]

    assert codes[:5] == [422] * 5
    assert codes[5] == 429


def test_today_and_history(auth, employee):
    other = EmployeeFactory()
    for emp, day in [(employee, date(2026, 10, 9)), (employee, MONDAY), (other, MONDAY)]:
        Attendance.objects.create(
            employee=emp,
            date=day,
            expected_start=at(day, 9),
            expected_end=at(day, 18),
            check_in_at=at(day, 9),
        )

    with time_machine.travel(at(MONDAY, 12), tick=False):
        today = auth.get("/api/v1/attendance/today/").json()
        history = auth.get("/api/v1/attendance/history/").json()
        ranged = auth.get("/api/v1/attendance/history/?from=2026-10-10&to=2026-10-12").json()

    assert today["date"] == "2026-10-12"
    assert today["attendance"]["date"] == "2026-10-12"
    assert today["shift_end"].startswith("2026-10-12T18:00:00")
    assert [r["date"] for r in history["results"]] == ["2026-10-12", "2026-10-09"]  # boshqa xodimniki yo'q
    assert [r["date"] for r in ranged["results"]] == ["2026-10-12"]


def test_history_bad_range(auth, employee):
    response = auth.get("/api/v1/attendance/history/?from=2026-10-12&to=2026-10-01")

    assert response.status_code == 400


# --- Rasmlar ---


@pytest.fixture
def attempt_with_photo(employee):
    attempt = AttendanceAttempt(employee=employee, kind="check_in", success=False, reason="face_mismatch")
    attempt.photo.save("a.jpg", ContentFile(PERSON_B))
    return attempt


def test_photo_visible_to_branch_manager_and_admin(api, employee, attempt_with_photo):
    manager = UserFactory(role="manager")
    employee.branch.managers.add(manager)
    url = f"/api/v1/photos/attempt/{attempt_with_photo.pk}/"

    api.force_authenticate(manager)
    response = api.get(url)
    assert response.status_code == 200
    assert b"".join(response.streaming_content) == PERSON_B
    assert response["Cache-Control"] == "private, no-store"

    api.force_authenticate(UserFactory(role="admin"))
    assert api.get(url).status_code == 200


@pytest.mark.parametrize("who", ["employee_self", "other_manager"])
def test_photo_hidden_from_others(api, employee, attempt_with_photo, who):
    if who == "employee_self":
        user = employee.user
    else:
        user = UserFactory(role="manager")
        BranchFactory().managers.add(user)
    api.force_authenticate(user)

    response = api.get(f"/api/v1/photos/attempt/{attempt_with_photo.pk}/")

    assert response.status_code == 403


def test_photo_x_accel_in_production(api, employee, attempt_with_photo, settings):
    settings.PROTECTED_MEDIA_X_ACCEL = True
    api.force_authenticate(UserFactory(role="admin"))

    response = api.get(f"/api/v1/photos/attempt/{attempt_with_photo.pk}/")

    assert response["X-Accel-Redirect"] == "/protected-media/" + attempt_with_photo.photo.name
    assert response.content == b""


def test_challenge_endpoint_returns_action(auth, employee):
    body = auth.post("/api/v1/attendance/challenge/").json()

    assert body["challenge"] in {"blink", "turn_left", "turn_right"}
    assert body["expires_in"] == 90
    assert len(body["nonce"]) > 20


def test_check_in_requires_challenge(auth, employee):
    issued = auth.post("/api/v1/attendance/challenge/").json()

    response = auth.post(
        "/api/v1/attendance/check-in/", {**OFFICE, "nonce": issued["nonce"], "photo": photo()}, format="multipart"
    )

    assert response.status_code == 400
    assert "challenge" in response.json()["details"]


# --- Oylik statistika, filtr, masofa va ishlangan vaqt ---


def make_day(employee, day, check_in=(9, 0), check_out=(18, 0), late=0, distance=12.4):
    return Attendance.objects.create(
        employee=employee,
        date=day,
        expected_start=at(day, 9),
        expected_end=at(day, 18),
        check_in_at=at(day, *check_in),
        check_in_status="late" if late else "on_time",
        late_minutes=late,
        check_out_at=at(day, *check_out) if check_out else None,
        check_in_distance_m=distance,
    )


def test_history_has_distance_and_worked_minutes(auth, employee):
    make_day(employee, MONDAY, check_in=(8, 48), check_out=(18, 5))

    with time_machine.travel(at(MONDAY, 20), tick=False):
        record = auth.get("/api/v1/attendance/history/").json()["results"][0]

    assert record["check_in_distance_m"] == 12
    assert record["check_out_distance_m"] is None
    assert record["worked_minutes"] == 9 * 60 + 17


def test_history_filter(auth, employee):
    make_day(employee, date(2026, 10, 9))
    make_day(employee, MONDAY, check_in=(9, 18), late=18)

    with time_machine.travel(at(MONDAY, 20), tick=False):
        late = auth.get("/api/v1/attendance/history/?filter=late").json()["results"]
        on_time = auth.get("/api/v1/attendance/history/?filter=on_time").json()["results"]
        bad = auth.get("/api/v1/attendance/history/?filter=xyz")

    assert [r["date"] for r in late] == ["2026-10-12"]
    assert [r["date"] for r in on_time] == ["2026-10-09"]
    assert bad.status_code == 400


def test_monthly_stats(auth, employee):
    make_day(employee, date(2026, 10, 1))  # 9 soat
    make_day(employee, date(2026, 10, 2), check_in=(9, 18), late=18)  # 8:42
    make_day(employee, date(2026, 10, 5), check_out=None)  # ketish yo'q
    make_day(employee, date(2026, 9, 30))  # boshqa oy
    make_day(EmployeeFactory(), date(2026, 10, 1))  # boshqa xodim

    with time_machine.travel(at(MONDAY, 12), tick=False):
        body = auth.get("/api/v1/attendance/stats/").json()

    assert body == {
        "month": "2026-10",
        "date_from": "2026-10-01",
        "date_to": "2026-10-31",
        "days_present": 3,
        "on_time": 2,
        "late": 1,
        "late_minutes": 18,
        "worked_minutes": 9 * 60 + 8 * 60 + 42,
        "discipline_percent": 67,
    }


def test_monthly_stats_other_month_and_empty(auth, employee):
    make_day(employee, date(2026, 9, 30))

    september = auth.get("/api/v1/attendance/stats/?month=2026-09").json()
    empty = auth.get("/api/v1/attendance/stats/?month=2026-08").json()
    bad = auth.get("/api/v1/attendance/stats/?month=2026-13")

    assert (september["days_present"], september["discipline_percent"]) == (1, 100)
    assert (empty["days_present"], empty["discipline_percent"]) == (0, None)
    assert bad.status_code == 400
