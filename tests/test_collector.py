"""Undiruvchilar: ofisdan tashqarida Keldim/Ketdim va tekshiruvchi tasdig'i."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
import time_machine
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from attendance.models import Attendance, AttendanceAttempt, OffsiteCheck
from attendance.nonce import issue_challenge
from attendance.services import Location, Submission, perform_check_in, perform_check_out
from attendance.stats import monthly_stats, worked_minutes_of
from faces.models import FaceTemplate

from .conftest import PERSON_A, PERSON_B, VECTORS
from .factories import BranchFactory, EmployeeFactory, UserFactory

pytestmark = pytest.mark.django_db
TZ = ZoneInfo("Asia/Tashkent")
MONDAY = date(2026, 10, 12)
BASE = "/api/v1/manage"

OFFICE = Location(lat=41.311081, lng=69.240562, accuracy=10, is_mock=False)
FIELD = Location(lat=41.329081, lng=69.240562, accuracy=12, is_mock=False)  # ofisdan ~2 km shimolda


def at(day, hour, minute=0):
    return datetime.combine(day, time(hour, minute), TZ)


def make_employee(employee_type="collector", branch=None):
    employee = EmployeeFactory(
        employee_type=employee_type,
        consent_given_at=at(MONDAY, 8),
        consent_version=1,
        **({"branch": branch} if branch else {}),
    )
    FaceTemplate.objects.create(employee=employee, embedding=VECTORS[PERSON_A], model_name="buffalo_l", det_score=0.9)
    return employee


@pytest.fixture
def collector(face_service):
    return make_employee()


def submit(employee, location=FIELD, contract="HN123", photo=PERSON_A):
    issued = issue_challenge(employee)
    return Submission(
        photo=photo, location=location, nonce=issued.nonce, challenge=issued.action, contract_number=contract
    )


def check_in(employee, moment, **kwargs):
    with time_machine.travel(moment, tick=False):
        return perform_check_in(employee, submit(employee, **kwargs))


def check_out(employee, moment, **kwargs):
    with time_machine.travel(moment, tick=False):
        return perform_check_out(employee, submit(employee, **kwargs))


# --- Check-in / check-out ---


def test_collector_offsite_check_in_waits_for_review(collector):
    result = check_in(collector, at(MONDAY, 9, 30))

    assert (result.success, result.reason) == (True, "pending_review")
    record = result.attendance
    assert record.check_in_review == "pending"
    assert record.check_in_status == "late" and record.late_minutes == 30  # vaqt qayd paytidan
    offsite = OffsiteCheck.objects.get(attendance=record)
    assert (offsite.kind, offsite.status, offsite.contract_number) == ("check_in", "pending", "HN123")
    assert (offsite.lat, offsite.lng, offsite.accuracy) == (FIELD.lat, FIELD.lng, FIELD.accuracy)
    assert offsite.distance_m == pytest.approx(2000, rel=0.05)
    assert AttendanceAttempt.objects.get(employee=collector).reason == "ok"


def test_offsite_without_contract_number_rejected_before_face(collector, face_service):
    result = check_in(collector, at(MONDAY, 9), contract="")

    assert (result.success, result.reason) == (False, "contract_number_required")
    assert result.details["distance_m"] == pytest.approx(2000, rel=0.05)
    assert face_service.calls == 0
    assert not Attendance.objects.exists()


def test_collector_in_office_needs_no_review(collector):
    result = check_in(collector, at(MONDAY, 9), location=OFFICE, contract="")

    assert (result.success, result.reason) == (True, "ok")
    assert result.attendance.check_in_review == ""
    assert not OffsiteCheck.objects.exists()


def test_office_employee_outside_still_out_of_range(face_service):
    employee = make_employee("office")

    result = check_in(employee, at(MONDAY, 9))

    assert (result.success, result.reason) == (False, "out_of_range")


@pytest.mark.parametrize(
    ("location", "photo", "reason"),
    [
        (Location(lat=FIELD.lat, lng=FIELD.lng, accuracy=10, is_mock=True), PERSON_A, "mock_location"),
        (Location(lat=FIELD.lat, lng=FIELD.lng, accuracy=500, is_mock=False), PERSON_A, "low_accuracy"),
        (FIELD, PERSON_B, "face_mismatch"),
    ],
)
def test_offsite_keeps_gps_and_face_checks(collector, location, photo, reason):
    result = check_in(collector, at(MONDAY, 9), location=location, photo=photo)

    assert (result.success, result.reason) == (False, reason)
    assert not OffsiteCheck.objects.exists()


def test_repeated_check_out_replaces_offsite_review(collector):
    check_in(collector, at(MONDAY, 9), location=OFFICE)

    first = check_out(collector, at(MONDAY, 17), contract="HN7")
    assert first.reason == "pending_review"
    assert first.attendance.check_out_review == "pending"

    second = check_out(collector, at(MONDAY, 18, 5), location=OFFICE, contract="")
    assert second.reason == "ok"
    assert second.attendance.check_out_review == ""
    assert not OffsiteCheck.objects.filter(kind="check_out").exists()


def test_api_normalizes_contract_number(collector):
    api = APIClient()
    api.force_authenticate(collector.user)
    with time_machine.travel(at(MONDAY, 9), tick=False):
        issued = api.post("/api/v1/attendance/challenge/").json()
        response = api.post(
            "/api/v1/attendance/check-in/",
            {
                "lat": str(FIELD.lat),
                "lng": str(FIELD.lng),
                "accuracy": "12",
                "is_mock": "false",
                "nonce": issued["nonce"],
                "challenge": issued["challenge"],
                "contract_number": "  hn-00123 ",
                "photo": SimpleUploadedFile("selfie.jpg", PERSON_A, content_type="image/jpeg"),
            },
            format="multipart",
        )

    assert response.status_code == 200, response.json()
    assert response.json()["code"] == "pending_review"
    assert response.json()["attendance"]["check_in_review"] == "pending"
    assert OffsiteCheck.objects.get().contract_number == "HN-00123"


def test_me_returns_employee_type(collector):
    api = APIClient()
    api.force_authenticate(collector.user)

    assert api.get("/api/v1/me/").json()["employee_type"] == "collector"


# --- Panel: tekshiruvchi ---


@pytest.fixture
def branch():
    return BranchFactory(name="Bosh ofis")


@pytest.fixture
def reviewer(branch):
    user = UserFactory(role="manager", can_review_collector_attendance=True)
    branch.managers.add(user)
    return user


@pytest.fixture
def pending(face_service, branch):
    employee = make_employee(branch=branch)
    return check_in(employee, at(MONDAY, 9)).attendance.offsite_checks.get()


def client_for(user):
    api = APIClient()
    api.force_authenticate(user)
    return api


def test_reviewer_lists_and_approves(reviewer, pending):
    api = client_for(reviewer)

    listed = api.get(f"{BASE}/offsite-checks/").json()["results"]
    assert [item["id"] for item in listed] == [pending.pk]
    item = listed[0]
    assert (item["contract_number"], item["kind"], item["status"], item["has_photo"]) == (
        "HN123",
        "check_in",
        "pending",
        True,
    )
    assert item["employee"]["employee_type"] == "collector"

    response = api.post(f"{BASE}/offsite-checks/{pending.pk}/approve/", {}, format="json")

    assert response.status_code == 200, response.json()
    assert (response.json()["status"], response.json()["reviewed_by_name"]) == (
        "approved",
        reviewer.get_full_name(),
    )
    assert Attendance.objects.get().check_in_review == "approved"
    assert api.get(f"{BASE}/offsite-checks/").json()["results"] == []


def test_reject_requires_comment_and_counts_as_absent(reviewer, pending):
    api = client_for(reviewer)

    assert api.post(f"{BASE}/offsite-checks/{pending.pk}/reject/", {}, format="json").status_code == 400
    response = api.post(
        f"{BASE}/offsite-checks/{pending.pk}/reject/", {"comment": "Mijoz manzilida emas"}, format="json"
    )
    assert response.status_code == 200
    assert response.json()["review_comment"] == "Mijoz manzilida emas"

    record = Attendance.objects.get()
    assert record.check_in_review == "rejected"
    with time_machine.travel(at(MONDAY, 20), tick=False):
        daily = api.get(f"{BASE}/attendance/daily/", {"date": MONDAY.isoformat()}).json()
    assert [row["status"] for row in daily] == ["absent"]
    assert monthly_stats(record.employee, 2026, 10)["days_present"] == 0


def test_second_decision_conflicts(reviewer, pending, branch):
    other = UserFactory(role="admin")
    client_for(reviewer).post(f"{BASE}/offsite-checks/{pending.pk}/approve/", {}, format="json")

    response = client_for(other).post(f"{BASE}/offsite-checks/{pending.pk}/reject/", {"comment": "x"}, format="json")

    assert response.status_code == 409
    assert response.json()["code"] == "already_reviewed"


def test_manager_without_flag_cannot_review(branch, pending):
    manager = UserFactory(role="manager")
    branch.managers.add(manager)
    api = client_for(manager)

    assert api.get(f"{BASE}/offsite-checks/").status_code == 403
    assert api.post(f"{BASE}/offsite-checks/{pending.pk}/approve/", {}, format="json").status_code == 403
    assert api.get(f"{BASE}/profile/").json()["can_review_collector_attendance"] is False


def test_reviewer_sees_only_own_branches(pending):
    foreign = UserFactory(role="manager", can_review_collector_attendance=True)
    foreign.managed_branches.add(BranchFactory())
    api = client_for(foreign)

    assert api.get(f"{BASE}/offsite-checks/").json()["results"] == []
    assert api.post(f"{BASE}/offsite-checks/{pending.pk}/approve/", {}, format="json").status_code == 404


def test_admin_reviews_without_flag(pending):
    admin = UserFactory(role="admin")
    api = client_for(admin)

    assert api.get(f"{BASE}/profile/").json()["can_review_collector_attendance"] is True
    assert api.post(f"{BASE}/offsite-checks/{pending.pk}/approve/", {}, format="json").status_code == 200


def test_count_marks_overdue_after_24_hours(reviewer, pending):
    api = client_for(reviewer)

    with time_machine.travel(pending.created_at + timedelta(hours=23)):
        assert api.get(f"{BASE}/offsite-checks/count/").json() == {"pending": 1, "overdue": 0}
    with time_machine.travel(pending.created_at + timedelta(hours=25)):
        assert api.get(f"{BASE}/offsite-checks/count/").json() == {"pending": 1, "overdue": 1}
        assert api.get(f"{BASE}/offsite-checks/").json()["results"][0]["is_overdue"] is True


def test_rejected_check_out_drops_worked_minutes(reviewer, face_service, branch):
    employee = make_employee(branch=branch)
    check_in(employee, at(MONDAY, 9), location=OFFICE)
    check_out(employee, at(MONDAY, 18))
    offsite = OffsiteCheck.objects.get(kind="check_out")

    client_for(reviewer).post(f"{BASE}/offsite-checks/{offsite.pk}/reject/", {"comment": "uyda"}, format="json")

    record = Attendance.objects.get()
    assert record.check_out_review == "rejected"
    assert worked_minutes_of(record) is None


def test_daily_summary_counts_pending(reviewer, pending):
    with time_machine.travel(at(MONDAY, 12), tick=False):
        summary = client_for(reviewer).get(f"{BASE}/dashboard/", {"date": MONDAY.isoformat()}).json()

    assert (summary["came"], summary["pending_review"]) == (1, 1)


def test_employee_type_filter(reviewer, branch):
    EmployeeFactory(branch=branch, employee_type="office")
    collector = EmployeeFactory(branch=branch, employee_type="collector")

    listed = client_for(reviewer).get(f"{BASE}/employees/", {"type": "collector"}).json()["results"]

    assert [item["id"] for item in listed] == [collector.pk]
