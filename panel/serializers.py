from datetime import timedelta

from django.contrib.auth import get_user_model, password_validation
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from accounts.models import ConsentText
from accounts.phone import normalize_phone
from attendance.models import AttendanceAttempt, OffsiteCheck, ReviewStatus
from organization.models import Branch, Employee, Holiday, Shift, ShiftDay

from .daily import STATUSES
from .period import MAX_DAYS
from .permissions import visible_branches


class PanelBranchBriefSerializer(serializers.ModelSerializer):
    class Meta:
        model = Branch
        fields = ["id", "name"]


class ProfileSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    full_name = serializers.CharField()
    phone = serializers.CharField()
    role = serializers.CharField()
    is_admin = serializers.BooleanField()
    can_review_collector_attendance = serializers.BooleanField()
    branches = PanelBranchBriefSerializer(many=True)


# --- Bosh sahifa va kunlik jadval ---


class DailySummarySerializer(serializers.Serializer):
    date = serializers.DateField()
    employees = serializers.IntegerField(help_text="Faol xodimlar")
    scheduled = serializers.IntegerField(help_text="Bugun ish kuni bo'lganlar")
    came = serializers.IntegerField()
    on_time = serializers.IntegerField()
    late = serializers.IntegerField()
    absent = serializers.IntegerField()
    waiting = serializers.IntegerField(help_text="Smena hali tugamagan, kelmagan")
    holiday = serializers.IntegerField(help_text="Bayram sababli kelmaganlar")
    day_off = serializers.IntegerField()
    checked_out = serializers.IntegerField()
    pending_review = serializers.IntegerField(help_text="Ofisdan tashqari qaydi tasdiq kutayotgan undiruvchilar")


class PanelEmployeeBriefSerializer(serializers.Serializer):
    id = serializers.IntegerField(source="pk")
    full_name = serializers.SerializerMethodField()
    phone = serializers.CharField(source="user.username")
    position = serializers.CharField()
    employee_type = serializers.ChoiceField(choices=Employee.Type.choices)
    branch = serializers.CharField(source="branch.name")

    def get_full_name(self, obj) -> str:
        return obj.user.get_full_name() or obj.user.username


class DailyRowSerializer(serializers.Serializer):
    employee = PanelEmployeeBriefSerializer()
    status = serializers.ChoiceField(choices=STATUSES)
    expected_start = serializers.DateTimeField(allow_null=True)
    expected_end = serializers.DateTimeField(allow_null=True)
    attendance_id = serializers.IntegerField(source="attendance.pk", allow_null=True, default=None)
    check_in_at = serializers.DateTimeField(source="attendance.check_in_at", allow_null=True, default=None)
    late_minutes = serializers.IntegerField(source="attendance.late_minutes", default=0)
    check_out_at = serializers.DateTimeField(source="attendance.check_out_at", allow_null=True, default=None)
    check_out_status = serializers.CharField(source="attendance.check_out_status", allow_blank=True, default="")
    early_leave_minutes = serializers.IntegerField(source="attendance.early_leave_minutes", default=0)
    worked_minutes = serializers.IntegerField(allow_null=True)
    holiday = serializers.CharField(allow_null=True, help_text="Bayram nomi (shu kun bayram bo'lsa)")
    has_check_in_photo = serializers.SerializerMethodField()
    check_in_review = serializers.CharField(
        source="attendance.check_in_review", allow_blank=True, default="", help_text="Bo'sh — ofisda qayd etilgan"
    )
    check_out_review = serializers.CharField(source="attendance.check_out_review", allow_blank=True, default="")

    def get_has_check_in_photo(self, obj) -> bool:
        return bool(obj.attendance and obj.attendance.check_in_photo)


class DailyQuerySerializer(serializers.Serializer):
    date = serializers.DateField(required=False)
    branch = serializers.IntegerField(required=False)
    status = serializers.ChoiceField(choices=STATUSES, required=False)


# --- Davr statistikasi ---


class StatsQuerySerializer(serializers.Serializer):
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    branch = serializers.IntegerField(required=False)

    def validate(self, attrs):
        today = timezone.localdate()
        attrs.setdefault("date_to", today)
        attrs.setdefault("date_from", attrs["date_to"].replace(day=1))
        if attrs["date_from"] > attrs["date_to"]:
            raise serializers.ValidationError({"date_from": "Boshlanish sanasi tugash sanasidan keyin bo'lmasin."})
        if (attrs["date_to"] - attrs["date_from"]).days + 1 > MAX_DAYS:
            raise serializers.ValidationError({"date_to": f"Davr {MAX_DAYS} kundan oshmasin."})
        return attrs


class StatsTotalsSerializer(serializers.Serializer):
    work_days = serializers.IntegerField(help_text="Ish kunlari (kelgan + kelmagan)")
    came = serializers.IntegerField()
    on_time = serializers.IntegerField()
    late = serializers.IntegerField()
    late_minutes = serializers.IntegerField(help_text="Kechikish daqiqalari jami")
    average_late_minutes = serializers.IntegerField(help_text="Bitta kechikishga o'rtacha daqiqa")
    average_check_in = serializers.CharField(allow_null=True, help_text="O'rtacha kelish vaqti, HH:MM")
    early_leave = serializers.IntegerField()
    absent = serializers.IntegerField()
    holiday = serializers.IntegerField()
    worked_minutes = serializers.IntegerField()


class StatsEmployeeRowSerializer(StatsTotalsSerializer):
    employee = PanelEmployeeBriefSerializer()


class StatsSummarySerializer(serializers.Serializer):
    date_from = serializers.DateField()
    date_to = serializers.DateField(help_text="Bugundan keyingi kunlar hisobga olinmaydi")
    employees_count = serializers.IntegerField()
    totals = StatsTotalsSerializer()
    employees = StatsEmployeeRowSerializer(many=True)


# --- Urinishlar ---


class AttemptSerializer(serializers.ModelSerializer):
    employee = PanelEmployeeBriefSerializer()
    kind_display = serializers.CharField(source="get_kind_display")
    reason_display = serializers.CharField(source="get_reason_display")
    distance_m = serializers.SerializerMethodField()
    has_photo = serializers.SerializerMethodField()

    class Meta:
        model = AttendanceAttempt
        fields = [
            "id",
            "employee",
            "kind",
            "kind_display",
            "success",
            "reason",
            "reason_display",
            "created_at",
            "distance_m",
            "accuracy",
            "has_photo",
        ]

    def get_distance_m(self, obj) -> int | None:
        return None if obj.distance_m is None else round(obj.distance_m)

    def get_has_photo(self, obj) -> bool:
        return bool(obj.photo)


class AttemptQuerySerializer(serializers.Serializer):
    success = serializers.BooleanField(required=False, default=False)
    branch = serializers.IntegerField(required=False)
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    reason = serializers.ChoiceField(choices=AttendanceAttempt.Reason.choices, required=False)


# --- Undiruvchilar: ofisdan tashqari qaydlar ---


class OffsiteCheckSerializer(serializers.ModelSerializer):
    employee = PanelEmployeeBriefSerializer(source="attendance.employee")
    attendance_id = serializers.IntegerField()
    date = serializers.DateField(source="attendance.date")
    kind_display = serializers.CharField(source="get_kind_display")
    status_display = serializers.CharField(source="get_status_display")
    checked_at = serializers.SerializerMethodField(help_text="Keldim/Ketdim vaqti (server)")
    distance_m = serializers.SerializerMethodField(help_text="Filialgacha masofa, metr")
    accuracy = serializers.SerializerMethodField(help_text="GPS aniqligi, metr")
    score = serializers.SerializerMethodField(help_text="Yuz mosligi (0..1)")
    check_in_status = serializers.CharField(source="attendance.check_in_status")
    late_minutes = serializers.IntegerField(source="attendance.late_minutes")
    has_photo = serializers.SerializerMethodField()
    is_overdue = serializers.SerializerMethodField(help_text="24 soatdan ko'p javobsiz")
    reviewed_by_name = serializers.SerializerMethodField()

    class Meta:
        model = OffsiteCheck
        fields = [
            "id",
            "employee",
            "attendance_id",
            "date",
            "kind",
            "kind_display",
            "status",
            "status_display",
            "checked_at",
            "contract_number",
            "lat",
            "lng",
            "accuracy",
            "distance_m",
            "score",
            "check_in_status",
            "late_minutes",
            "has_photo",
            "created_at",
            "is_overdue",
            "reviewed_by_name",
            "reviewed_at",
            "review_comment",
        ]
        read_only_fields = fields  # faqat javob uchun — sxemada hamma maydon majburiy

    def _is_check_in(self, obj) -> bool:
        return obj.kind == OffsiteCheck.Kind.CHECK_IN

    @extend_schema_field(OpenApiTypes.DATETIME)
    def get_checked_at(self, obj):
        value = obj.attendance.check_in_at if self._is_check_in(obj) else obj.attendance.check_out_at
        return serializers.DateTimeField().to_representation(value) if value else None

    def get_distance_m(self, obj) -> int:
        return round(obj.distance_m)

    def get_accuracy(self, obj) -> int | None:
        return None if obj.accuracy is None else round(obj.accuracy)

    def get_score(self, obj) -> float | None:
        value = obj.attendance.check_in_score if self._is_check_in(obj) else obj.attendance.check_out_score
        return None if value is None else round(value, 3)

    def get_has_photo(self, obj) -> bool:
        return bool(obj.attendance.check_in_photo if self._is_check_in(obj) else obj.attendance.check_out_photo)

    def get_is_overdue(self, obj) -> bool:
        return obj.status == ReviewStatus.PENDING and obj.created_at < overdue_before()

    def get_reviewed_by_name(self, obj) -> str | None:
        user = obj.reviewed_by
        return (user.get_full_name() or user.username) if user else None


REVIEW_OVERDUE_HOURS = 24


def overdue_before():
    return timezone.now() - timedelta(hours=REVIEW_OVERDUE_HOURS)


class OffsiteCheckQuerySerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=[*ReviewStatus.values, "all"], required=False, default="pending")
    branch = serializers.IntegerField(required=False)
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)


class OffsiteReviewSerializer(serializers.Serializer):
    comment = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class OffsiteRejectSerializer(serializers.Serializer):
    comment = serializers.CharField(max_length=500, help_text="Rad etish sababi (majburiy)")


class OffsiteCountSerializer(serializers.Serializer):
    pending = serializers.IntegerField()
    overdue = serializers.IntegerField(help_text=f"{REVIEW_OVERDUE_HOURS} soatdan ko'p javobsiz")


# --- Xodimlar ---


class PanelShiftBriefSerializer(serializers.ModelSerializer):
    class Meta:
        model = Shift
        fields = ["id", "name"]


class PanelEmployeeSerializer(serializers.ModelSerializer):
    phone = serializers.CharField(source="user.username", read_only=True)
    first_name = serializers.CharField(source="user.first_name", read_only=True)
    last_name = serializers.CharField(source="user.last_name", read_only=True)
    branch = PanelBranchBriefSerializer(read_only=True)
    shift = PanelShiftBriefSerializer(read_only=True)
    is_enrolled = serializers.BooleanField(read_only=True)
    has_consent = serializers.BooleanField(read_only=True)

    class Meta:
        model = Employee
        fields = [
            "id",
            "phone",
            "first_name",
            "last_name",
            "position",
            "employee_type",
            "branch",
            "shift",
            "is_active",
            "can_enroll",
            "is_enrolled",
            "has_consent",
        ]


def _scoped_branch_field():
    return serializers.PrimaryKeyRelatedField(queryset=Branch.objects.all())


class EmployeeWriteMixin:
    def validate_branch(self, branch):
        user = self.context["request"].user
        if not visible_branches(user).filter(pk=branch.pk).exists():
            raise serializers.ValidationError("Bu filialga ruxsatingiz yo'q.")
        return branch


class EmployeeCreateSerializer(EmployeeWriteMixin, serializers.Serializer):
    phone = serializers.CharField(help_text="Masalan: +998 90 123 45 67")
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150)
    position = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    employee_type = serializers.ChoiceField(choices=Employee.Type.choices)
    branch = _scoped_branch_field()
    shift = serializers.PrimaryKeyRelatedField(queryset=Shift.objects.all())
    can_enroll = serializers.BooleanField(default=True)

    def validate_phone(self, value):
        phone = normalize_phone(value)
        if phone is None:
            raise serializers.ValidationError("Telefon raqami noto'g'ri.")
        if get_user_model().objects.filter(username=phone).exists():
            raise serializers.ValidationError("Bu telefon raqami bilan foydalanuvchi allaqachon mavjud.")
        return phone

    def validate(self, attrs):
        candidate = get_user_model()(
            username=attrs["phone"], first_name=attrs["first_name"], last_name=attrs["last_name"]
        )
        try:
            password_validation.validate_password(attrs["password"], candidate)
        except DjangoValidationError as error:
            raise serializers.ValidationError({"password": list(error.messages)}) from error
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        user = get_user_model().objects.create_user(
            username=validated_data["phone"],
            password=validated_data["password"],
            first_name=validated_data["first_name"],
            last_name=validated_data["last_name"],
            role="employee",
        )
        return Employee.objects.create(
            user=user,
            branch=validated_data["branch"],
            shift=validated_data["shift"],
            position=validated_data["position"],
            employee_type=validated_data["employee_type"],
            can_enroll=validated_data["can_enroll"],
        )


class EmployeeUpdateSerializer(EmployeeWriteMixin, serializers.Serializer):
    first_name = serializers.CharField(max_length=150, required=False)
    last_name = serializers.CharField(max_length=150, required=False)
    position = serializers.CharField(max_length=150, required=False, allow_blank=True)
    employee_type = serializers.ChoiceField(choices=Employee.Type.choices, required=False)
    branch = _scoped_branch_field()
    shift = serializers.PrimaryKeyRelatedField(queryset=Shift.objects.all(), required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["branch"].required = False

    @transaction.atomic
    def update(self, employee, validated_data):
        user = employee.user
        for field in ("first_name", "last_name"):
            if field in validated_data:
                setattr(user, field, validated_data[field])
        user.save(update_fields=["first_name", "last_name"])
        for field in ("position", "employee_type", "branch", "shift"):
            if field in validated_data:
                setattr(employee, field, validated_data[field])
        employee.save()
        return employee


class SetPasswordSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_password(self, value):
        try:
            password_validation.validate_password(value, self.context["employee"].user)
        except DjangoValidationError as error:
            raise serializers.ValidationError(list(error.messages)) from error
        return value


# --- Filiallar va smenalar ---


class PanelBranchSerializer(serializers.ModelSerializer):
    employee_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Branch
        fields = ["id", "name", "address", "lat", "lng", "radius_m", "is_active", "employee_count"]


class PanelShiftDaySerializer(serializers.ModelSerializer):
    class Meta:
        model = ShiftDay
        fields = ["weekday", "start_time", "end_time"]

    def validate(self, attrs):
        if attrs["end_time"] <= attrs["start_time"]:
            raise serializers.ValidationError("Tugash vaqti boshlanishdan keyin bo'lishi kerak.")
        return attrs


class PanelShiftSerializer(serializers.ModelSerializer):
    days = PanelShiftDaySerializer(many=True)
    employee_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Shift
        fields = ["id", "name", "grace_minutes", "days", "employee_count"]

    def validate_days(self, days):
        weekdays = [d["weekday"] for d in days]
        if len(weekdays) != len(set(weekdays)):
            raise serializers.ValidationError("Har hafta kuni bir marta bo'lishi kerak.")
        return days

    @transaction.atomic
    def create(self, validated_data):
        days = validated_data.pop("days")
        shift = Shift.objects.create(**validated_data)
        ShiftDay.objects.bulk_create(ShiftDay(shift=shift, **day) for day in days)
        return shift

    @transaction.atomic
    def update(self, shift, validated_data):
        days = validated_data.pop("days", None)
        for field, value in validated_data.items():
            setattr(shift, field, value)
        shift.save()
        if days is not None:
            # Kunlar to'liq almashtiriladi (yozuvi yo'q kun — dam olish).
            shift.days.all().delete()
            ShiftDay.objects.bulk_create(ShiftDay(shift=shift, **day) for day in days)
        return shift


# --- Bayramlar ---


class PanelHolidaySerializer(serializers.ModelSerializer):
    branch = serializers.PrimaryKeyRelatedField(
        queryset=Branch.objects.all(), allow_null=True, required=False, help_text="Bo'sh — barcha filiallar"
    )
    branch_name = serializers.CharField(source="branch.name", read_only=True, allow_null=True, default=None)

    class Meta:
        model = Holiday
        fields = ["id", "date", "name", "branch", "branch_name"]
        validators = []  # takrorlanish quyida o'zbekcha xabar bilan tekshiriladi

    def validate(self, attrs):
        day = attrs.get("date", getattr(self.instance, "date", None))
        branch = attrs["branch"] if "branch" in attrs else getattr(self.instance, "branch", None)
        clash = Holiday.objects.filter(date=day, branch=branch)
        if self.instance:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            message = "Bu filialda shu sana allaqachon bayram." if branch else "Shu sana allaqachon umumiy bayram."
            raise serializers.ValidationError({"date": message})
        return attrs


class HolidayQuerySerializer(serializers.Serializer):
    year = serializers.IntegerField(required=False, min_value=2000, max_value=2100)
    branch = serializers.IntegerField(required=False)


# --- Rozilik matnlari ---


class PanelConsentTextSerializer(serializers.ModelSerializer):
    accepted_count = serializers.IntegerField(
        read_only=True, default=0, help_text="Shu versiyaga rozi bo'lgan xodimlar"
    )
    is_locked = serializers.SerializerMethodField(help_text="Faol yoki rozilik olingan matn tahrirlanmaydi")

    class Meta:
        model = ConsentText
        fields = ["id", "version", "text", "is_active", "created_at", "accepted_count", "is_locked"]
        read_only_fields = ["version", "is_active", "created_at"]

    def get_is_locked(self, obj) -> bool:
        return is_consent_locked(obj)


def is_consent_locked(text: ConsentText) -> bool:
    """Faol, rozilik olingan yoki faoldan eski (ilgari ishlatilgan) versiya — o'zgarmaydi."""
    if text.is_active or getattr(text, "accepted_count", 0):
        return True
    active = ConsentText.objects.filter(is_active=True).values_list("version", flat=True).first()
    return active is not None and text.version < active
