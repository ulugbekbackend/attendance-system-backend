from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import ConsentText, User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "first_name", "last_name", "role", "is_active")
    list_filter = ("role", "can_review_collector_attendance", "is_active", "is_staff")
    search_fields = ("username", "first_name", "last_name")
    fieldsets = BaseUserAdmin.fieldsets + (("Rol", {"fields": ("role", "can_review_collector_attendance")}),)
    add_fieldsets = BaseUserAdmin.add_fieldsets + (("Rol", {"fields": ("role", "can_review_collector_attendance")}),)


@admin.register(ConsentText)
class ConsentTextAdmin(admin.ModelAdmin):
    list_display = ("version", "is_active", "created_at")
    list_filter = ("is_active",)
