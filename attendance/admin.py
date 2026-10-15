from django.contrib import admin

from .models import Attendance, AttendanceAttempt, OffsiteCheck

EMPLOYEE_SEARCH = ("employee__user__first_name", "employee__user__last_name", "employee__user__username")


@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = (
        "employee",
        "date",
        "status",
        "check_in_at",
        "check_in_status",
        "late_minutes",
        "check_out_at",
        "check_out_status",
        "early_leave_minutes",
        "overtime_minutes",
        "check_in_review",
        "check_out_review",
    )
    list_filter = (
        "date",
        "status",
        "check_in_status",
        "check_out_status",
        "check_in_review",
        "check_out_review",
        "employee__branch",
    )
    search_fields = EMPLOYEE_SEARCH
    list_select_related = ("employee__user",)
    date_hierarchy = "date"
    # Rasmlar ochiq URL bilan ko'rsatilmaydi (himoyalangan endpoint orqali).
    exclude = ("check_in_photo", "check_out_photo")

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AttendanceAttempt)
class AttendanceAttemptAdmin(admin.ModelAdmin):
    list_display = ("employee", "created_at", "kind", "success", "reason", "distance_m", "accuracy", "score")
    list_filter = ("success", "kind", "reason", "created_at", "employee__branch")
    search_fields = EMPLOYEE_SEARCH
    list_select_related = ("employee__user",)
    date_hierarchy = "created_at"
    exclude = ("photo",)

    # Urinishlar logi — faqat o'qish uchun.
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(OffsiteCheck)
class OffsiteCheckAdmin(admin.ModelAdmin):
    """Ofisdan tashqari qaydlar — ko'rish uchun; tasdiqlash panelda (tekshiruvchi qarori kim tomonidan yozilsin)."""

    list_display = ("attendance", "kind", "status", "contract_number", "distance_m", "created_at", "reviewed_by")
    list_filter = ("status", "kind", "created_at", "attendance__employee__branch")
    search_fields = (
        "contract_number",
        "attendance__employee__user__first_name",
        "attendance__employee__user__last_name",
        "attendance__employee__user__username",
    )
    list_select_related = ("attendance__employee__user", "reviewed_by")
    date_hierarchy = "created_at"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
