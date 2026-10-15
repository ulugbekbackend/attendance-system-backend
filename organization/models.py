from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class Branch(models.Model):
    name = models.CharField("nomi", max_length=200)
    address = models.CharField("manzil", max_length=300, blank=True)
    lat = models.FloatField("kenglik (lat)", validators=[MinValueValidator(-90), MaxValueValidator(90)])
    lng = models.FloatField("uzunlik (lng)", validators=[MinValueValidator(-180), MaxValueValidator(180)])
    radius_m = models.PositiveIntegerField(
        "radius (metr)",
        default=100,
        help_text="Ofis markazidan ruxsat etilgan masofa, metrda kiritiladi. Masalan: 100",
    )
    is_active = models.BooleanField("faol", default=True)
    managers = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        verbose_name="menejerlar",
        related_name="managed_branches",
        blank=True,
        limit_choices_to={"role": "manager"},
        help_text="Bu filial ma'lumotlarini ko'ra oladigan menejerlar.",
    )

    class Meta:
        verbose_name = "filial"
        verbose_name_plural = "filiallar"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Shift(models.Model):
    """Ish jadvali. Kunlar bo'yicha vaqtlar — ShiftDay; yozuvi yo'q kun — dam olish."""

    name = models.CharField("nomi", max_length=100, unique=True)
    grace_minutes = models.PositiveIntegerField(
        "kechikishga ruxsat (daqiqa)",
        default=10,
        help_text="Shu daqiqagacha kelgan xodim 'kechikdi' deb belgilanmaydi.",
    )

    class Meta:
        verbose_name = "smena"
        verbose_name_plural = "smenalar"
        ordering = ["name"]

    def __str__(self):
        return self.name


class ShiftDay(models.Model):
    class Weekday(models.IntegerChoices):
        MONDAY = 0, "Dushanba"
        TUESDAY = 1, "Seshanba"
        WEDNESDAY = 2, "Chorshanba"
        THURSDAY = 3, "Payshanba"
        FRIDAY = 4, "Juma"
        SATURDAY = 5, "Shanba"
        SUNDAY = 6, "Yakshanba"

    shift = models.ForeignKey(Shift, on_delete=models.CASCADE, related_name="days", verbose_name="smena")
    weekday = models.PositiveSmallIntegerField("hafta kuni", choices=Weekday.choices)
    start_time = models.TimeField("boshlanish")
    end_time = models.TimeField("tugash")

    class Meta:
        verbose_name = "smena kuni"
        verbose_name_plural = "smena kunlari"
        ordering = ["shift", "weekday"]
        constraints = [
            models.UniqueConstraint(
                fields=["shift", "weekday"],
                name="shift_day_unique_weekday",
                violation_error_message="Bu smenada shu hafta kuni allaqachon bor.",
            ),
            # Smenalar kunduzgi: yarim tundan o'tmaydi.
            models.CheckConstraint(
                condition=models.Q(end_time__gt=models.F("start_time")),
                name="shift_day_end_after_start",
                violation_error_message="Tugash vaqti boshlanish vaqtidan keyin bo'lishi kerak.",
            ),
        ]

    def __str__(self):
        return f"{self.shift} — {self.get_weekday_display()} {self.start_time:%H:%M}–{self.end_time:%H:%M}"


class Employee(models.Model):
    class Type(models.TextChoices):
        OFFICE = "office", "Ofis xodimi"
        COLLECTOR = "collector", "Undiruvchi"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="employee", verbose_name="foydalanuvchi"
    )
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="employees", verbose_name="filial")
    shift = models.ForeignKey(Shift, on_delete=models.PROTECT, related_name="employees", verbose_name="smena")
    position = models.CharField("lavozim", max_length=150, blank=True)
    employee_type = models.CharField(
        "xodim turi",
        max_length=16,
        choices=Type.choices,
        default=Type.OFFICE,
        help_text="Undiruvchi ofisdan tashqarida ham Keldim/Ketdim qila oladi — tekshiruvchi tasdiqlaydi.",
    )
    is_active = models.BooleanField("faol", default=True)
    can_enroll = models.BooleanField(
        "yuz ro'yxatiga ruxsat",
        default=False,
        help_text="Yoqilsa, xodim ilovada yuzini ro'yxatdan o'tkaza oladi. Muvaffaqiyatli enroll'dan keyin o'chadi.",
    )
    consent_given_at = models.DateTimeField("rozilik berilgan vaqt", null=True, blank=True)
    consent_version = models.PositiveIntegerField("rozilik matni versiyasi", null=True, blank=True)

    class Meta:
        verbose_name = "xodim"
        verbose_name_plural = "xodimlar"
        ordering = ["user__last_name", "user__first_name"]

    def __str__(self):
        return str(self.user)

    @property
    def has_consent(self) -> bool:
        return self.consent_given_at is not None

    @property
    def is_collector(self) -> bool:
        return self.employee_type == self.Type.COLLECTOR


class Holiday(models.Model):
    """Bayram / ishlanmaydigan kun. Shu kuni kelmagan xodim "kelmadi" emas, "bayram" deb ko'rinadi.

    Kelgan xodimning check-in'i odatdagidek qabul qilinadi (bayramda ishlash taqiqlanmaydi).
    """

    date = models.DateField("sana")
    name = models.CharField("nomi", max_length=150)
    branch = models.ForeignKey(
        Branch,
        on_delete=models.CASCADE,
        related_name="holidays",
        verbose_name="filial",
        null=True,
        blank=True,
        help_text="Bo'sh qoldirilsa — barcha filiallar uchun.",
    )
    created_at = models.DateTimeField("yaratilgan", auto_now_add=True)

    class Meta:
        verbose_name = "bayram kuni"
        verbose_name_plural = "bayram kunlari"
        ordering = ["date"]
        constraints = [
            models.UniqueConstraint(
                fields=["date", "branch"],
                name="holiday_unique_branch_date",
                violation_error_message="Bu filialda shu sana allaqachon bayram.",
            ),
            models.UniqueConstraint(
                fields=["date"],
                condition=models.Q(branch__isnull=True),
                name="holiday_unique_common_date",
                violation_error_message="Shu sana allaqachon umumiy bayram.",
            ),
        ]

    def __str__(self):
        return f"{self.date:%d.%m.%Y} — {self.name}" + (f" ({self.branch})" if self.branch_id else "")
