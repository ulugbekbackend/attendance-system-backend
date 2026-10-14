import uuid

from django.db import models


def attendance_photo_path(instance, filename):
    # Fayl nomidan xodimni bilib bo'lmasin: faqat UUID.
    return f"attendance/{uuid.uuid4().hex}.jpg"


class Attendance(models.Model):
    """Bir xodimning bir kundagi davomat yozuvi. Vaqtlar faqat server vaqti."""

    class Status(models.TextChoices):
        PRESENT = "present", "Keldi"
        ABSENT = "absent", "Kelmadi"
        MISSING_CHECK_OUT = "missing_check_out", "Ketish qayd etilmagan"

    class CheckInStatus(models.TextChoices):
        ON_TIME = "on_time", "O'z vaqtida"
        LATE = "late", "Kechikdi"

    class CheckOutStatus(models.TextChoices):
        NORMAL = "normal", "Normal"
        EARLY_LEAVE = "early_leave", "Erta ketdi"

    employee = models.ForeignKey(
        "organization.Employee", on_delete=models.PROTECT, related_name="attendances", verbose_name="xodim"
    )
    date = models.DateField("sana", help_text="Check-in kuni (server vaqti, Asia/Tashkent).")
    # O'sha kungi ShiftDay vaqtlari nusxasi: smena keyin o'zgarsa ham eski kun hisobi buzilmaydi.
    expected_start = models.DateTimeField("rejadagi boshlanish")
    expected_end = models.DateTimeField("rejadagi tugash")
    status = models.CharField("holat", max_length=20, choices=Status.choices, default=Status.PRESENT)

    check_in_at = models.DateTimeField("kelgan vaqt", null=True, blank=True)
    check_in_status = models.CharField("kelish holati", max_length=10, choices=CheckInStatus.choices, blank=True)
    check_in_distance_m = models.FloatField("kelishda masofa (m)", null=True, blank=True)
    check_in_score = models.FloatField("kelishda yuz mosligi", null=True, blank=True)
    check_in_photo = models.ImageField("kelishdagi rasm", upload_to=attendance_photo_path, blank=True)

    check_out_at = models.DateTimeField("ketgan vaqt", null=True, blank=True)
    check_out_status = models.CharField("ketish holati", max_length=15, choices=CheckOutStatus.choices, blank=True)
    check_out_distance_m = models.FloatField("ketishda masofa (m)", null=True, blank=True)
    check_out_score = models.FloatField("ketishda yuz mosligi", null=True, blank=True)
    check_out_photo = models.ImageField("ketishdagi rasm", upload_to=attendance_photo_path, blank=True)

    late_minutes = models.PositiveIntegerField(
        "kechikish (daqiqa)", default=0, help_text="Ish boshlanishidan hisoblanadi (grace faqat holat chegarasi)."
    )
    early_leave_minutes = models.PositiveIntegerField("erta ketish (daqiqa)", default=0)
    overtime_minutes = models.PositiveIntegerField(
        "smenadan keyin ishlagan (daqiqa)", default=0, help_text="Xom qiymat; hisobga olish qoidasi hali ochiq."
    )

    class Meta:
        verbose_name = "davomat"
        verbose_name_plural = "davomat"
        ordering = ["-date", "employee"]
        constraints = [
            models.UniqueConstraint(
                fields=["employee", "date"],
                name="attendance_unique_employee_date",
                violation_error_message="Bu xodim uchun shu kunga yozuv allaqachon bor.",
            ),
        ]
        indexes = [models.Index(fields=["date", "status"])]

    def __str__(self):
        return f"{self.employee} — {self.date}"


class AttendanceAttempt(models.Model):
    """Har bir check-in / check-out / enroll urinishi (muvaffaqiyatli yoki rad etilgan)."""

    class Kind(models.TextChoices):
        CHECK_IN = "check_in", "Kelish"
        CHECK_OUT = "check_out", "Ketish"
        ENROLL = "enroll", "Yuz ro'yxati"

    class Reason(models.TextChoices):
        OK = "ok", "Muvaffaqiyatli"
        MOCK_LOCATION = "mock_location", "Soxta lokatsiya"
        LOW_ACCURACY = "low_accuracy", "GPS aniqligi past"
        OUT_OF_RANGE = "out_of_range", "Ofisdan tashqarida"
        NO_FACE = "no_face", "Yuz topilmadi"
        MULTIPLE_FACES = "multiple_faces", "Bir nechta yuz"
        FACE_TOO_SMALL = "face_too_small", "Yuz juda kichik"
        LOW_QUALITY = "low_quality", "Rasm sifati past"
        INVALID_IMAGE = "invalid_image", "Rasmni o'qib bo'lmadi"
        IMAGE_TOO_LARGE = "image_too_large", "Rasm juda katta"
        FACE_MISMATCH = "face_mismatch", "Yuz mos kelmadi"
        ENROLL_INCONSISTENT = "enroll_inconsistent", "Enroll rasmlarida turli odam"
        ENROLL_NOT_ALLOWED = "enroll_not_allowed", "Enroll'ga ruxsat yo'q"
        NO_CONSENT = "no_consent", "Rozilik yo'q"
        NOT_ENROLLED = "not_enrolled", "Yuz ro'yxatdan o'tmagan"
        INACTIVE_EMPLOYEE = "inactive_employee", "Xodim faol emas"
        NOT_WORK_DAY = "not_work_day", "Ish kuni emas"
        OUTSIDE_SHIFT_WINDOW = "outside_shift_window", "Smena vaqtidan tashqarida"
        NOT_CHECKED_IN = "not_checked_in", "Kelish qayd etilmagan"
        ALREADY_DONE = "already_done", "Allaqachon qayd etilgan"
        INVALID_NONCE = "invalid_nonce", "Yaroqsiz yoki eskirgan so'rov"
        SPOOF_DETECTED = "spoof_detected", "Rasm orqali aldash shubhasi"
        FACE_SERVICE_ERROR = "face_service_error", "Yuz servisi xatosi"

    employee = models.ForeignKey(
        "organization.Employee", on_delete=models.PROTECT, related_name="attempts", verbose_name="xodim"
    )
    kind = models.CharField("turi", max_length=10, choices=Kind.choices)
    success = models.BooleanField("muvaffaqiyatli")
    reason = models.CharField("sabab", max_length=25, choices=Reason.choices)
    lat = models.FloatField("kenglik", null=True, blank=True)
    lng = models.FloatField("uzunlik", null=True, blank=True)
    accuracy = models.FloatField("GPS aniqligi (m)", null=True, blank=True)
    distance_m = models.FloatField("filialgacha masofa (m)", null=True, blank=True)
    score = models.FloatField("yuz mosligi", null=True, blank=True)
    photo = models.ImageField("rasm", upload_to=attendance_photo_path, blank=True)
    created_at = models.DateTimeField("vaqt", auto_now_add=True)

    class Meta:
        verbose_name = "urinish"
        verbose_name_plural = "urinishlar"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["employee", "-created_at"]),
            models.Index(fields=["success", "-created_at"]),
        ]

    def __str__(self):
        return f"{self.employee} — {self.get_kind_display()} — {self.get_reason_display()}"
