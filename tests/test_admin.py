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
