import pytest
from django.contrib.admin.sites import site
from django.test import RequestFactory

from attendance.models import Attendance, AttendanceAttempt
from organization.models import Employee

from .factories import UserFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin_request():
    request = RequestFactory().get("/admin/")
    request.user = UserFactory(is_staff=True, is_superuser=True, role="admin")
    return request


@pytest.mark.parametrize("model", [Employee, Attendance, AttendanceAttempt])
def test_hard_delete_disabled_in_admin(model, admin_request):
    assert site._registry[model].has_delete_permission(admin_request) is False


def test_attempts_are_read_only_in_admin(admin_request):
    model_admin = site._registry[AttendanceAttempt]

    assert model_admin.has_add_permission(admin_request) is False
    assert model_admin.has_change_permission(admin_request) is False


@pytest.mark.parametrize(
    "url",
    [
        "/admin/organization/employee/",
        "/admin/organization/branch/add/",
        "/admin/organization/shift/add/",
        "/admin/attendance/attendance/",
        "/admin/attendance/attendanceattempt/",
        "/admin/faces/facetemplate/",
        "/admin/accounts/consenttext/",
    ],
)
def test_admin_pages_open(client, url):
    client.force_login(UserFactory(is_staff=True, is_superuser=True, role="admin"))

    assert client.get(url).status_code == 200


def test_admin_employee_actions(client, django_capture_on_commit_callbacks):
    from .factories import EmployeeFactory

    client.force_login(UserFactory(is_staff=True, is_superuser=True, role="admin"))
    employee = EmployeeFactory(can_enroll=False)

    with django_capture_on_commit_callbacks(execute=True):
        response = client.post(
            "/admin/organization/employee/",
            {"action": "action_deactivate", "_selected_action": [employee.pk]},
        )

    assert response.status_code == 302
    employee.refresh_from_db()
    assert employee.is_active is False


ADD_URL = "/admin/organization/employee/add/"


@pytest.fixture
def admin_client(client):
    client.force_login(UserFactory(is_staff=True, is_superuser=True, role="admin"))
    return client


def employee_form(**overrides):
    from .factories import BranchFactory, ShiftFactory

    data = {
        "phone": "+998 90 777-66-55",
        "first_name": "Ali",
        "last_name": "Valiyev",
        "position": "Kassir",
        "password1": "Kuchli-parol-2026",
        "password2": "Kuchli-parol-2026",
        "branch": BranchFactory().pk,
        "shift": ShiftFactory().pk,
        "employee_type": "office",
        "can_enroll": "on",
    }
    data.update(overrides)
    return data


def test_add_employee_in_one_form(admin_client):
    from django.contrib.auth import authenticate

    response = admin_client.post(ADD_URL, employee_form())

    assert response.status_code == 302, response.context["adminform"].form.errors
    employee = Employee.objects.get(user__username="998907776655")
    assert (employee.user.first_name, employee.user.last_name, employee.user.role) == ("Ali", "Valiyev", "employee")
    assert (employee.position, employee.can_enroll) == ("Kassir", True)
    assert employee.user.is_staff is False
    assert authenticate(username="998907776655", password="Kuchli-parol-2026") == employee.user


def test_add_form_page_shows_login_fields(admin_client):
    content = admin_client.get(ADD_URL).content.decode()

    for field in ("phone", "password1", "password2", "first_name", "last_name", "branch", "shift", "can_enroll"):
        assert f'name="{field}"' in content
    assert 'name="user"' not in content


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"phone": "12345"}, "phone"),
        ({"password2": "boshqa-parol-2026"}, "password2"),
        ({"password1": "123", "password2": "123"}, "password1"),
    ],
)
def test_add_employee_validation(admin_client, overrides, field):
    from django.contrib.auth import get_user_model

    response = admin_client.post(ADD_URL, employee_form(**overrides))

    assert response.status_code == 200
    assert field in response.context["adminform"].form.errors
    assert not get_user_model().objects.filter(role="employee").exists()


def test_add_employee_duplicate_phone(admin_client):
    UserFactory(username="998907776655")

    response = admin_client.post(ADD_URL, employee_form())

    assert "phone" in response.context["adminform"].form.errors


def test_change_employee_page_still_works(admin_client):
    from .factories import EmployeeFactory

    employee = EmployeeFactory()

    response = admin_client.get(f"/admin/organization/employee/{employee.pk}/change/")

    assert response.status_code == 200
    assert 'name="password1"' not in response.content.decode()
