"""Boshqaruv paneli: kim kira oladi va nimani ko'radi.

- Admin (superuser yoki rol `admin`) — hamma filial; filial va smenalarni o'zgartira oladi.
- Menejer (rol `manager`) — faqat `Branch.managers` orqali biriktirilgan filiallar; filial/smenani faqat ko'radi.
- Xodim — panelga kira olmaydi.
"""

from rest_framework.permissions import SAFE_METHODS, BasePermission

from organization.models import Branch, Employee


def is_admin(user) -> bool:
    return bool(user and user.is_authenticated and (user.is_superuser or user.role == "admin"))


def is_panel_user(user) -> bool:
    return bool(user and user.is_authenticated and user.is_active and (is_admin(user) or user.role == "manager"))


def visible_branches(user):
    if is_admin(user):
        return Branch.objects.all()
    return Branch.objects.filter(managers=user)


def visible_employees(user):
    return Employee.objects.filter(branch__in=visible_branches(user))


class IsPanelUser(BasePermission):
    message = "Boshqaruv paneli faqat menejer va adminlar uchun."

    def has_permission(self, request, view):
        return is_panel_user(request.user)


class IsAdminOrReadOnly(BasePermission):
    """Filial va smenalar: menejer ko'radi, faqat admin o'zgartiradi."""

    message = "Bu amal faqat admin uchun."

    def has_permission(self, request, view):
        return is_panel_user(request.user) and (request.method in SAFE_METHODS or is_admin(request.user))


class IsAdmin(BasePermission):
    """Faqat admin (masalan, rozilik matnlari)."""

    message = "Bu bo'lim faqat admin uchun."

    def has_permission(self, request, view):
        return is_panel_user(request.user) and is_admin(request.user)
