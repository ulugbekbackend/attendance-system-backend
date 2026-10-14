from rest_framework.permissions import BasePermission

from config.exceptions import ApiError


class IsEmployee(BasePermission):
    """Mobil ilova endpoint'lari: faqat `Employee` yozuvi bor foydalanuvchi."""

    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False
        if not hasattr(request.user, "employee"):
            raise ApiError("not_employee", "Bu ilova faqat xodimlar uchun.", status_code=403)
        return True


def can_view_employee_data(user, employee) -> bool:
    """Admin hamma filialni, menejer faqat o'ziga biriktirilgan filiallarni ko'radi."""
    if not (user and user.is_authenticated and user.is_active):
        return False
    if user.is_superuser or user.role == "admin":
        return True
    if user.role == "manager":
        return user.managed_branches.filter(pk=employee.branch_id).exists()
    return False
