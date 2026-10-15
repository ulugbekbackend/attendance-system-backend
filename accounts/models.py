from django.contrib.auth.models import AbstractUser
from django.contrib.auth.models import UserManager as BaseUserManager
from django.core.validators import RegexValidator
from django.db import models

phone_validator = RegexValidator(
    regex=r"^998\d{9}$",
    message="Telefon raqami 998XXXXXXXXX formatida bo'lishi kerak (faqat raqamlar).",
)


class UserManager(BaseUserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fields):
        # `createsuperuser` bilan yaratilgan hisob — admin roli bilan (default "employee" emas).
        extra_fields.setdefault("role", User.Role.ADMIN)
        return super().create_superuser(username, email, password, **extra_fields)


class User(AbstractUser):
    class Role(models.TextChoices):
        EMPLOYEE = "employee", "Xodim"
        MANAGER = "manager", "Menejer"
        ADMIN = "admin", "Admin"

    # Login telefon raqami bilan: username = normallashtirilgan telefon (998XXXXXXXXX).
    username = models.CharField(
        "telefon raqami",
        max_length=12,
        unique=True,
        validators=[phone_validator],
        help_text="998XXXXXXXXX formatida, faqat raqamlar. Masalan: 998901234567",
        error_messages={"unique": "Bu telefon raqami bilan foydalanuvchi allaqachon mavjud."},
    )
    role = models.CharField("rol", max_length=16, choices=Role.choices, default=Role.EMPLOYEE)
    can_review_collector_attendance = models.BooleanField(
        "undiruvchilar davomatini tasdiqlaydi",
        default=False,
        help_text="Undiruvchilarning ofisdan tashqaridagi Keldim/Ketdim'ini tasdiqlaydi yoki rad etadi "
        "(o'z filiallari bo'yicha). Admin bu belgisiz ham tasdiqlay oladi.",
    )

    objects = UserManager()

    class Meta:
        verbose_name = "foydalanuvchi"
        verbose_name_plural = "foydalanuvchilar"

    def __str__(self):
        full_name = self.get_full_name()
        return f"{full_name} ({self.username})" if full_name else self.username


class ConsentText(models.Model):
    """Biometrik ma'lumotga rozilik matni. Ilova faol matnni backend'dan oladi."""

    version = models.PositiveIntegerField("versiya", unique=True)
    text = models.TextField("matn")
    is_active = models.BooleanField("faol", default=False)
    created_at = models.DateTimeField("yaratilgan", auto_now_add=True)

    class Meta:
        verbose_name = "rozilik matni"
        verbose_name_plural = "rozilik matnlari"
        ordering = ["-version"]
        constraints = [
            models.UniqueConstraint(
                fields=["is_active"],
                condition=models.Q(is_active=True),
                name="consent_text_single_active",
                violation_error_message="Faqat bitta rozilik matni faol bo'lishi mumkin.",
            ),
        ]

    def __str__(self):
        return f"v{self.version}" + (" (faol)" if self.is_active else "")
