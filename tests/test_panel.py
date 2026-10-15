from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest
import time_machine
from rest_framework.test import APIClient

from accounts.models import ConsentText
from attendance.models import Attendance, AttendanceAttempt
from faces.models import FaceTemplate
from organization.models import Employee, Holiday, Shift

from .factories import BranchFactory, EmployeeFactory, ShiftFactory, UserFactory

pytestmark = pytest.mark.django_db
TZ = ZoneInfo("Asia/Tashkent")
MONDAY = date(2026, 10, 12)
SUNDAY = date(2026, 10, 18)
BASE = "/api/v1/manage"


def at(day, hour, minute=0):
    return datetime.combine(day, time(hour, minute), TZ)


@pytest.fixture
def branch():
    return BranchFactory(name="Bosh ofis")


@pytest.fixture
def other_branch():
    return BranchFactory(name="Chilonzor")


@pytest.fixture
def manager(branch):
    user = UserFactory(role="manager")
    branch.managers.add(user)
    return user


@pytest.fixture
def admin():
    return UserFactory(role="admin")


def client_for(user):
    api = APIClient()
    api.force_authenticate(user)
    return api


def checked_in(employee, day, hour=9, minute=0, late=0, out=None):
    return Attendance.objects.create(
        employee=employee,
        date=day,
        expected_start=at(day, 9),
        expected_end=at(day, 18),
        check_in_at=at(day, hour, minute),
        check_in_status="late" if late else "on_time",
        late_minutes=late,
        check_out_at=at(day, *out) if out else None,
    )


# --- Kirish huquqi ---


def test_employee_and_anonymous_cannot_use_panel():
    assert APIClient().get(f"{BASE}/profile/").status_code == 401
    response = client_for(EmployeeFactory().user).get(f"{BASE}/profile/")
    assert response.status_code == 403


def test_profile_shows_role_and_branches(manager, admin, branch, other_branch):
    body = client_for(manager).get(f"{BASE}/profile/").json()
    assert (body["role"], body["is_admin"]) == ("manager", False)
    assert [b["name"] for b in body["branches"]] == ["Bosh ofis"]

    body = client_for(admin).get(f"{BASE}/profile/").json()
    assert body["is_admin"] is True
    assert {b["name"] for b in body["branches"]} == {"Bosh ofis", "Chilonzor"}


# --- Kunlik jadval va bosh sahifa ---


def test_daily_statuses_and_dashboard(manager, branch, other_branch):
    on_time = EmployeeFactory(branch=branch)
    late = EmployeeFactory(branch=branch)
    missing = EmployeeFactory(branch=branch)
    EmployeeFactory(branch=branch, is_active=False)
    EmployeeFactory(branch=other_branch)  # boshqa filial — menejerga ko'rinmaydi
    checked_in(on_time, MONDAY, 8, 55, out=(18, 5))
    checked_in(late, MONDAY, 9, 25, late=25)
    api = client_for(manager)

    with time_machine.travel(at(MONDAY, 12), tick=False):
        rows = api.get(f"{BASE}/attendance/daily/").json()
        noon = api.get(f"{BASE}/dashboard/").json()
    with time_machine.travel(at(MONDAY, 19), tick=False):
        evening = api.get(f"{BASE}/dashboard/").json()

    statuses = {r["employee"]["id"]: r["status"] for r in rows}
    assert statuses == {on_time.pk: "present", late.pk: "late", missing.pk: "waiting"}
    assert rows[0]["status"] == "late"  # muammolilar yuqorida
    late_row = next(r for r in rows if r["status"] == "late")
    assert late_row["late_minutes"] == 25
    assert next(r for r in rows if r["status"] == "present")["worked_minutes"] == 9 * 60 + 10
    assert noon == {
        "date": "2026-10-12",
        "employees": 3,
        "scheduled": 3,
        "came": 2,
        "on_time": 1,
        "late": 1,
        "absent": 0,
        "waiting": 1,
        "holiday": 0,
        "day_off": 0,
        "checked_out": 1,
        "pending_review": 0,
    }
    assert (evening["absent"], evening["waiting"]) == (1, 0)


def test_daily_day_off_and_date_param(manager, branch):
    EmployeeFactory(branch=branch)

    rows = client_for(manager).get(f"{BASE}/attendance/daily/?date={SUNDAY}").json()

    assert [r["status"] for r in rows] == ["day_off"]


def test_daily_branch_filter_for_admin(admin, branch, other_branch):
    EmployeeFactory(branch=branch)
    EmployeeFactory(branch=other_branch)
    api = client_for(admin)

    assert len(api.get(f"{BASE}/attendance/daily/?date={MONDAY}").json()) == 2
    assert len(api.get(f"{BASE}/attendance/daily/?date={MONDAY}&branch={branch.pk}").json()) == 1


def test_daily_status_filter(manager, branch):
    on_time = EmployeeFactory(branch=branch)
    late = EmployeeFactory(branch=branch)
    checked_in(on_time, MONDAY, 8, 55)
    checked_in(late, MONDAY, 9, 25, late=25)
    api = client_for(manager)

    rows = api.get(f"{BASE}/attendance/daily/?date={MONDAY}&status=late").json()
    assert [r["employee"]["id"] for r in rows] == [late.pk]
    response = api.get(f"{BASE}/attendance/daily/?date={MONDAY}&status=nope")
    assert (response.status_code, response.json()["code"]) == (400, "validation_error")


def test_daily_holiday_common_and_branch(manager, branch, other_branch):
    came = EmployeeFactory(branch=branch)
    stayed = EmployeeFactory(branch=branch)
    Holiday.objects.create(date=MONDAY, name="Filial bayrami", branch=branch)
    Holiday.objects.create(date=MONDAY, name="Boshqa filial bayrami", branch=other_branch)
    checked_in(came, MONDAY, 9, 0)  # bayramda ham kelish qabul qilinadi
    api = client_for(manager)

    with time_machine.travel(at(MONDAY, 19), tick=False):
        rows = api.get(f"{BASE}/attendance/daily/").json()
        dashboard = api.get(f"{BASE}/dashboard/").json()

    by_id = {r["employee"]["id"]: r for r in rows}
    assert by_id[came.pk]["status"] == "present"
    assert (by_id[stayed.pk]["status"], by_id[stayed.pk]["holiday"]) == ("holiday", "Filial bayrami")
    assert (dashboard["scheduled"], dashboard["holiday"], dashboard["absent"]) == (1, 1, 0)


def test_daily_common_holiday_applies_to_all_branches(admin, branch, other_branch):
    EmployeeFactory(branch=branch)
    EmployeeFactory(branch=other_branch)
    Holiday.objects.create(date=MONDAY, name="Mustaqillik kuni")

    with time_machine.travel(at(MONDAY, 19), tick=False):
        rows = client_for(admin).get(f"{BASE}/attendance/daily/").json()

    assert [r["status"] for r in rows] == ["holiday", "holiday"]


# --- Davr statistikasi ---


def test_stats_summary_counts_and_scope(manager, branch, other_branch):
    ali = EmployeeFactory(branch=branch, user=UserFactory(last_name="Aliyev"))
    vali = EmployeeFactory(branch=branch, user=UserFactory(last_name="Valiyev"))
    EmployeeFactory(branch=other_branch)  # menejerga ko'rinmaydi
    tuesday, wednesday = date(2026, 10, 13), date(2026, 10, 14)
    checked_in(ali, MONDAY, 8, 50, out=(18, 0))
    checked_in(ali, tuesday, 9, 20, late=20, out=(17, 0))
    Attendance.objects.filter(employee=ali, date=tuesday).update(check_out_status="early_leave")
    checked_in(vali, MONDAY, 9, 40, late=40)
    Holiday.objects.create(date=wednesday, name="Bayram")

    with time_machine.travel(at(wednesday, 19), tick=False):
        body = client_for(manager).get(f"{BASE}/stats/summary/?date_from={MONDAY}&date_to=2026-10-31").json()

    assert (body["date_from"], body["date_to"], body["employees_count"]) == ("2026-10-12", "2026-10-14", 2)
    assert body["totals"] == {
        "work_days": 4,  # Ali 2 kun keldi, Vali 1 keldi + 1 kelmadi; chorshanba — bayram
        "came": 3,
        "on_time": 1,
        "late": 2,
        "late_minutes": 60,
        "average_late_minutes": 30,
        "average_check_in": "09:17",  # (8:50 + 9:20 + 9:40) / 3
        "early_leave": 1,
        "absent": 1,
        "holiday": 2,
        "worked_minutes": 9 * 60 + 10 + 7 * 60 + 40,
    }
    rows = {r["employee"]["id"]: r for r in body["employees"]}
    assert (rows[ali.pk]["came"], rows[ali.pk]["average_check_in"]) == (2, "09:05")
    assert (rows[vali.pk]["absent"], rows[vali.pk]["late_minutes"]) == (1, 40)


def test_stats_summary_default_period_and_limits(manager, branch):
    EmployeeFactory(branch=branch)
    api = client_for(manager)

    with time_machine.travel(at(MONDAY, 19), tick=False):
        body = api.get(f"{BASE}/stats/summary/").json()
        too_long = api.get(f"{BASE}/stats/summary/?date_from=2026-08-01&date_to=2026-10-12")
        reversed_ = api.get(f"{BASE}/stats/summary/?date_from=2026-10-12&date_to=2026-10-01")

    assert (body["date_from"], body["date_to"]) == ("2026-10-01", "2026-10-12")
    assert body["employees"][0]["average_check_in"] is None
    assert too_long.status_code == 400 and "date_to" in too_long.json()["details"]
    assert reversed_.status_code == 400 and "date_from" in reversed_.json()["details"]


# --- Urinishlar ---


def test_attempts_failed_and_scoped(manager, branch, other_branch):
    mine = EmployeeFactory(branch=branch)
    foreign = EmployeeFactory(branch=other_branch)
    with time_machine.travel(at(MONDAY, 9), tick=False):
        AttendanceAttempt.objects.create(
            employee=mine, kind="check_in", success=False, reason="face_mismatch", distance_m=12.6
        )
        AttendanceAttempt.objects.create(employee=mine, kind="check_in", success=True, reason="ok")
        AttendanceAttempt.objects.create(employee=foreign, kind="check_in", success=False, reason="out_of_range")

    with time_machine.travel(at(MONDAY, 12), tick=False):
        body = client_for(manager).get(f"{BASE}/attempts/").json()

    assert body["count"] == 1
    attempt = body["results"][0]
    assert (attempt["reason"], attempt["reason_display"], attempt["distance_m"]) == (
        "face_mismatch",
        "Yuz mos kelmadi",
        13,
    )
    assert attempt["has_photo"] is False


# --- Xodimlar ---


def test_employee_list_scoped_with_search(manager, branch, other_branch):
    EmployeeFactory(branch=branch, user=UserFactory(first_name="Ali", last_name="Valiyev"))
    EmployeeFactory(branch=branch, user=UserFactory(first_name="Vali", last_name="Aliyev"))
    EmployeeFactory(branch=other_branch, user=UserFactory(first_name="Ali", last_name="Begona"))
    api = client_for(manager)

    assert api.get(f"{BASE}/employees/").json()["count"] == 2
    found = api.get(f"{BASE}/employees/?search=valiyev").json()["results"]
    assert [e["last_name"] for e in found] == ["Valiyev"]
    assert found[0]["is_enrolled"] is False


def test_create_employee(manager, branch):
    shift = ShiftFactory()

    response = client_for(manager).post(
        f"{BASE}/employees/",
        {
            "phone": "+998 90 555-44-33",
            "password": "Kuchli-parol-2026",
            "first_name": "Ali",
            "last_name": "Valiyev",
            "position": "Kassir",
            "employee_type": "collector",
            "branch": branch.pk,
            "shift": shift.pk,
        },
        format="json",
    )

    assert response.status_code == 201, response.json()
    body = response.json()
    assert (body["phone"], body["branch"]["name"], body["can_enroll"]) == ("998905554433", "Bosh ofis", True)
    assert body["employee_type"] == "collector"
    employee = Employee.objects.get(pk=body["id"])
    assert employee.user.check_password("Kuchli-parol-2026")
    assert employee.user.role == "employee" and employee.user.is_staff is False


def test_manager_cannot_create_in_foreign_branch(manager, other_branch):
    response = client_for(manager).post(
        f"{BASE}/employees/",
        {
            "phone": "905554433",
            "password": "Kuchli-parol-2026",
            "first_name": "A",
            "employee_type": "office",
            "last_name": "B",
            "branch": other_branch.pk,
            "shift": ShiftFactory().pk,
        },
        format="json",
    )

    assert response.status_code == 400
    assert "branch" in response.json()["details"]


def test_create_employee_validation(manager, branch):
    shift = ShiftFactory()
    UserFactory(username="998905554433")
    api = client_for(manager)

    duplicate = api.post(
        f"{BASE}/employees/",
        {
            "phone": "905554433",
            "password": "Kuchli-parol-2026",
            "first_name": "A",
            "employee_type": "office",
            "last_name": "B",
            "branch": branch.pk,
            "shift": shift.pk,
        },
        format="json",
    )
    weak = api.post(
        f"{BASE}/employees/",
        {
            "phone": "905554400",
            "password": "123",
            "first_name": "A",
            "employee_type": "office",
            "last_name": "B",
            "branch": branch.pk,
            "shift": shift.pk,
        },
        format="json",
    )

    assert "phone" in duplicate.json()["details"]
    assert "password" in weak.json()["details"]


def test_update_employee_and_actions(manager, branch, django_capture_on_commit_callbacks):
    employee = EmployeeFactory(branch=branch, can_enroll=False)
    FaceTemplate.objects.create(employee=employee, embedding=[0.1] * 512, model_name="buffalo_l", det_score=0.9)
    new_shift = ShiftFactory(name="Yangi smena")
    api = client_for(manager)
    url = f"{BASE}/employees/{employee.pk}"

    patched = api.patch(f"{url}/", {"first_name": "Yangi", "shift": new_shift.pk}, format="json").json()
    assert (patched["first_name"], patched["shift"]["name"]) == ("Yangi", "Yangi smena")

    assert api.post(f"{url}/open-enroll/").json()["can_enroll"] is True
    assert api.post(f"{url}/close-enroll/").json()["can_enroll"] is False
    assert api.post(f"{url}/open-enroll/").json()["can_enroll"] is True
    with django_capture_on_commit_callbacks(execute=True):
        reset = api.post(f"{url}/reset-face/").json()
    assert (reset["is_enrolled"], reset["can_enroll"]) == (False, True)

    assert api.post(f"{url}/set-password/", {"password": "123"}, format="json").status_code == 400
    assert api.post(f"{url}/set-password/", {"password": "Yangi-parol-2026"}, format="json").status_code == 204
    employee.user.refresh_from_db()
    assert employee.user.check_password("Yangi-parol-2026")

    with django_capture_on_commit_callbacks(execute=True):
        assert api.post(f"{url}/deactivate/").json()["is_active"] is False
    assert api.post(f"{url}/open-enroll/").status_code == 409
    assert api.post(f"{url}/close-enroll/").status_code == 409

    activated = api.post(f"{url}/activate/").json()
    assert (activated["is_active"], activated["is_enrolled"], activated["can_enroll"]) == (True, False, True)
    employee.user.refresh_from_db()
    assert employee.user.is_active
    assert api.post(f"{url}/activate/").json()["code"] == "already_active"


def test_manager_cannot_touch_foreign_employee(manager, other_branch):
    foreign = EmployeeFactory(branch=other_branch)

    assert client_for(manager).post(f"{BASE}/employees/{foreign.pk}/deactivate/").status_code == 404


# --- Filiallar va smenalar ---


def test_branches_read_for_manager_write_for_admin(manager, admin, branch, other_branch):
    EmployeeFactory(branch=branch)
    body = client_for(manager).get(f"{BASE}/branches/").json()
    assert [(b["name"], b["employee_count"]) for b in body] == [("Bosh ofis", 1)]

    payload = {"name": "Yunusobod", "address": "", "lat": 41.36, "lng": 69.28, "radius_m": 150}
    assert client_for(manager).post(f"{BASE}/branches/", payload, format="json").status_code == 403
    created = client_for(admin).post(f"{BASE}/branches/", payload, format="json")
    assert created.status_code == 201
    patched = client_for(admin).patch(f"{BASE}/branches/{created.json()['id']}/", {"radius_m": 80}, format="json")
    assert patched.json()["radius_m"] == 80


def test_shift_create_update_and_validation(manager, admin):
    api = client_for(admin)
    days = [{"weekday": d, "start_time": "09:00", "end_time": "18:00"} for d in range(5)]

    created = api.post(f"{BASE}/shifts/", {"name": "Test", "grace_minutes": 5, "days": days}, format="json")
    assert created.status_code == 201, created.json()
    shift_id = created.json()["id"]
    assert len(created.json()["days"]) == 5

    saturday = [{"weekday": 5, "start_time": "09:00", "end_time": "15:00"}]
    updated = api.patch(f"{BASE}/shifts/{shift_id}/", {"days": saturday}, format="json").json()
    assert [(d["weekday"], d["end_time"]) for d in updated["days"]] == [(5, "15:00:00")]

    bad_time = [{"weekday": 0, "start_time": "18:00", "end_time": "09:00"}]
    duplicate = [days[0], days[0]]
    assert api.post(f"{BASE}/shifts/", {"name": "X", "days": bad_time}, format="json").status_code == 400
    assert api.post(f"{BASE}/shifts/", {"name": "Y", "days": duplicate}, format="json").status_code == 400
    assert client_for(manager).post(f"{BASE}/shifts/", {"name": "Z", "days": []}, format="json").status_code == 403
    assert Shift.objects.filter(name="Test").exists()


@pytest.mark.parametrize(
    ("password", "missing"),
    [
        ("kuchsizparol1", "katta harf"),
        ("KUCHSIZPAROL1", "kichik harf"),
        ("KuchsizParol", "raqam"),
    ],
)
def test_password_complexity_required(manager, branch, password, missing):
    response = client_for(manager).post(
        f"{BASE}/employees/",
        {
            "phone": "905550000",
            "password": password,
            "first_name": "A",
            "employee_type": "office",
            "last_name": "B",
            "branch": branch.pk,
            "shift": ShiftFactory().pk,
        },
        format="json",
    )

    assert response.status_code == 400
    messages = " ".join(response.json()["details"]["password"])
    assert missing in messages


def test_set_password_complexity(manager, branch):
    employee = EmployeeFactory(branch=branch)
    url = f"{BASE}/employees/{employee.pk}/set-password/"
    api = client_for(manager)

    weak = api.post(url, {"password": "faqatkichik1"}, format="json")
    strong = api.post(url, {"password": "Yaxshi-Parol7"}, format="json")

    assert weak.status_code == 400
    assert strong.status_code == 204


# --- Bayramlar ---


def test_holidays_admin_crud_and_duplicate(admin, branch):
    api = client_for(admin)

    common = api.post(f"{BASE}/holidays/", {"date": "2026-09-01", "name": "Mustaqillik kuni"}, format="json")
    assert common.status_code == 201, common.json()
    assert (common.json()["branch"], common.json()["branch_name"]) == (None, None)
    local = api.post(
        f"{BASE}/holidays/", {"date": "2026-09-01", "name": "Filial kuni", "branch": branch.pk}, format="json"
    )
    assert local.status_code == 201, local.json()

    duplicate = api.post(f"{BASE}/holidays/", {"date": "2026-09-01", "name": "Takror"}, format="json")
    assert duplicate.status_code == 400
    assert duplicate.json()["details"]["date"] == ["Shu sana allaqachon umumiy bayram."]

    holiday_id = common.json()["id"]
    renamed = api.patch(f"{BASE}/holidays/{holiday_id}/", {"name": "Mustaqillik bayrami"}, format="json")
    assert (renamed.status_code, renamed.json()["name"]) == (200, "Mustaqillik bayrami")
    assert api.delete(f"{BASE}/holidays/{holiday_id}/").status_code == 204
    assert list(Holiday.objects.values_list("name", flat=True)) == ["Filial kuni"]


def test_holidays_manager_reads_own_and_common_only(manager, branch, other_branch):
    Holiday.objects.create(date=date(2026, 9, 1), name="Mustaqillik kuni")
    Holiday.objects.create(date=date(2026, 9, 2), name="Mening filialim", branch=branch)
    Holiday.objects.create(date=date(2026, 9, 3), name="Boshqa filial", branch=other_branch)
    Holiday.objects.create(date=date(2025, 9, 1), name="O'tgan yil")
    api = client_for(manager)

    names = [h["name"] for h in api.get(f"{BASE}/holidays/?year=2026").json()]
    assert names == ["Mustaqillik kuni", "Mening filialim"]
    response = api.post(f"{BASE}/holidays/", {"date": "2026-10-01", "name": "X"}, format="json")
    assert response.status_code == 403


# --- Rozilik matnlari ---


def test_consent_texts_admin_only(manager):
    assert client_for(manager).get(f"{BASE}/consent-texts/").status_code == 403


def test_consent_text_draft_edit_and_activate(admin, branch):
    v1 = ConsentText.objects.create(version=1, text="Eski matn", is_active=True)
    EmployeeFactory(branch=branch, consent_version=1, consent_given_at=at(MONDAY, 9))
    api = client_for(admin)

    draft = api.post(f"{BASE}/consent-texts/", {"text": "Yangi matn"}, format="json")
    assert draft.status_code == 201, draft.json()
    assert (draft.json()["version"], draft.json()["is_active"], draft.json()["is_locked"]) == (2, False, False)
    draft_id = draft.json()["id"]
    edited = api.patch(f"{BASE}/consent-texts/{draft_id}/", {"text": "Yangi matn (tahrir)"}, format="json")
    assert edited.status_code == 200

    old = api.patch(f"{BASE}/consent-texts/{v1.pk}/", {"text": "X"}, format="json")
    assert (old.status_code, old.json()["code"]) == (409, "consent_text_locked")

    activated = api.post(f"{BASE}/consent-texts/{draft_id}/activate/")
    assert (activated.status_code, activated.json()["is_active"]) == (200, True)
    assert list(ConsentText.objects.filter(is_active=True).values_list("version", flat=True)) == [2]

    listed = {t["version"]: t for t in api.get(f"{BASE}/consent-texts/").json()}
    assert (listed[1]["accepted_count"], listed[1]["is_locked"]) == (1, True)
    again = api.post(f"{BASE}/consent-texts/{v1.pk}/activate/")  # eski versiyaga qaytib bo'lmaydi
    assert again.status_code == 409
    assert api.delete(f"{BASE}/consent-texts/{draft_id}/").status_code == 409


def test_consent_text_draft_can_be_deleted(admin):
    api = client_for(admin)
    draft_id = api.post(f"{BASE}/consent-texts/", {"text": "Qoralama"}, format="json").json()["id"]

    assert api.delete(f"{BASE}/consent-texts/{draft_id}/").status_code == 204
    assert not ConsentText.objects.exists()
