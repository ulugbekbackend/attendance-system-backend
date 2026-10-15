from django.contrib import admin, messages

from .forms import EmployeeCreationForm
from .models import Branch, Employee, Holiday, Shift, ShiftDay
from .services import activate_employee, close_enroll, deactivate_employee, open_enroll, reset_face


@admin.register(Branch)
class BranchAdmin(admin.ModelAdmin):
    list_display = ("name", "address", "radius_m", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name", "address")
    filter_horizontal = ("managers",)


class ShiftDayInline(admin.TabularInline):
    model = ShiftDay
    extra = 0
    max_num = 7
    ordering = ("weekday",)


@admin.register(Shift)
class ShiftAdmin(admin.ModelAdmin):
    list_display = ("name", "grace_minutes", "work_days")
    search_fields = ("name",)
    inlines = [ShiftDayInline]

    @admin.display(description="ish kunlari")
    def work_days(self, obj):
        return ", ".join(
            f"{d.get_weekday_display()[:2]} {d.start_time:%H:%M}–{d.end_time:%H:%M}" for d in obj.days.all()
        )

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("days")


@admin.register(Holiday)
class HolidayAdmin(admin.ModelAdmin):
    list_display = ("date", "name", "branch")
    list_filter = ("branch",)
    date_hierarchy = "date"


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = (
        "__str__",
        "branch",
        "shift",
        "position",
        "employee_type",
        "is_active",
        "can_enroll",
        "is_enrolled",
        "has_consent",
    )
    list_filter = ("is_active", "employee_type", "branch", "shift", "can_enroll")
    search_fields = ("user__first_name", "user__last_name", "user__username", "position")
    list_select_related = ("user", "branch", "shift")
    autocomplete_fields = ("user",)
    readonly_fields = ("consent_given_at", "consent_version")
    actions = ["action_open_enroll", "action_close_enroll", "action_reset_face", "action_deactivate", "action_activate"]

    # Qo'shish sahifasi: login + parol + ism + filial/smena bitta formada.
    add_fieldsets = (
        ("Kirish ma'lumotlari", {"fields": ("phone", "password1", "password2")}),
        ("Shaxsiy ma'lumotlar", {"fields": ("first_name", "last_name", "position", "employee_type")}),
        ("Ish joyi", {"fields": ("branch", "shift", "can_enroll")}),
    )

    def get_form(self, request, obj=None, **kwargs):
        if obj is None:
            kwargs["form"] = EmployeeCreationForm
        return super().get_form(request, obj, **kwargs)

    def get_fieldsets(self, request, obj=None):
        return self.add_fieldsets if obj is None else super().get_fieldsets(request, obj)

    def get_readonly_fields(self, request, obj=None):
        return () if obj is None else self.readonly_fields

    @admin.display(boolean=True, description="yuz ro'yxatda")
    def is_enrolled(self, obj):
        return obj.face_templates.exists()

    @admin.display(boolean=True, description="rozilik")
    def has_consent(self, obj):
        return obj.has_consent

    def has_delete_permission(self, request, obj=None):
        # Xodim o'chirilmaydi — "Deaktiv qilish" ishlatiladi (davomat tarixi saqlanadi).
        return False

    @admin.action(description="Yuz ro'yxatini ochish")
    def action_open_enroll(self, request, queryset):
        for employee in queryset:
            open_enroll(employee)
        self.message_user(request, f"{queryset.count()} ta xodimga yuz ro'yxatiga ruxsat berildi.", messages.SUCCESS)

    @admin.action(description="Yuz ro'yxatini yopish")
    def action_close_enroll(self, request, queryset):
        for employee in queryset:
            close_enroll(employee)
        self.message_user(request, f"{queryset.count()} ta xodimning yuz ro'yxati yopildi.", messages.SUCCESS)

    @admin.action(description="Yuzni qayta o'rnatish (eski shablonlar o'chadi)")
    def action_reset_face(self, request, queryset):
        for employee in queryset:
            reset_face(employee)
        self.message_user(request, f"{queryset.count()} ta xodimning yuzi qayta o'rnatildi.", messages.SUCCESS)

    @admin.action(description="Deaktiv qilish (yuz ma'lumotlari o'chadi, tarix qoladi)")
    def action_deactivate(self, request, queryset):
        for employee in queryset:
            deactivate_employee(employee)
        self.message_user(request, f"{queryset.count()} ta xodim deaktiv qilindi.", messages.SUCCESS)

    @admin.action(description="Qayta faollashtirish")
    def action_activate(self, request, queryset):
        inactive = queryset.filter(is_active=False)
        count = inactive.count()
        for employee in inactive:
            activate_employee(employee)
        self.message_user(request, f"{count} ta xodim qayta faollashtirildi.", messages.SUCCESS)
