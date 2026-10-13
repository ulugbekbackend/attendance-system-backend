from django.contrib import admin

from .models import FaceTemplate


@admin.register(FaceTemplate)
class FaceTemplateAdmin(admin.ModelAdmin):
    list_display = ("employee", "model_name", "det_score", "created_at")
    list_filter = ("model_name", "employee__branch")
    search_fields = ("employee__user__first_name", "employee__user__last_name", "employee__user__username")
    list_select_related = ("employee__user",)
    # Embedding va rasm admin'da ko'rsatilmaydi (biometrik ma'lumot); faqat enroll orqali yaratiladi.
    exclude = ("embedding", "photo")
    readonly_fields = ("employee", "model_name", "det_score", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
