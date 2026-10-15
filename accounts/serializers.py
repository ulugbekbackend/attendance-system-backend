from rest_framework import serializers

from attendance.shifts import get_shift_window
from organization.models import Employee

from .phone import normalize_phone


class LoginSerializer(serializers.Serializer):
    phone = serializers.CharField(help_text="Masalan: +998 90 123 45 67 yoki 901234567")
    password = serializers.CharField(trim_whitespace=False, write_only=True)

    def validate_phone(self, value):
        phone = normalize_phone(value)
        if phone is None:
            raise serializers.ValidationError("Telefon raqami noto'g'ri.")
        return phone


class TokenPairSerializer(serializers.Serializer):
    access = serializers.CharField()
    refresh = serializers.CharField()


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class BranchBriefSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    lat = serializers.FloatField()
    lng = serializers.FloatField()
    radius_m = serializers.IntegerField()


class ShiftDaySerializer(serializers.Serializer):
    weekday = serializers.IntegerField()
    start_time = serializers.TimeField(format="%H:%M")
    end_time = serializers.TimeField(format="%H:%M")


class TodayShiftSerializer(serializers.Serializer):
    start = serializers.DateTimeField()
    end = serializers.DateTimeField()


class ShiftSerializer(serializers.Serializer):
    name = serializers.CharField()
    grace_minutes = serializers.IntegerField()
    days = ShiftDaySerializer(many=True)


class MeSerializer(serializers.Serializer):
    server_time = serializers.DateTimeField()
    role = serializers.CharField()
    phone = serializers.CharField()
    first_name = serializers.CharField()
    last_name = serializers.CharField()
    position = serializers.CharField()
    employee_type = serializers.ChoiceField(
        choices=Employee.Type.choices, help_text="collector — ofisdan tashqarida ham qayd eta oladi"
    )
    branch = BranchBriefSerializer()
    shift = ShiftSerializer()
    today_shift = TodayShiftSerializer(allow_null=True)
    is_enrolled = serializers.BooleanField()
    can_enroll = serializers.BooleanField()
    has_consent = serializers.BooleanField()
    consent_version = serializers.IntegerField(allow_null=True)

    @staticmethod
    def build(employee, now, today):
        user = employee.user
        window = get_shift_window(employee, today)
        return {
            "server_time": now,
            "role": user.role,
            "phone": user.username,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "position": employee.position,
            "employee_type": employee.employee_type,
            "branch": employee.branch,
            "shift": {
                "name": employee.shift.name,
                "grace_minutes": employee.shift.grace_minutes,
                "days": employee.shift.days.all(),
            },
            "today_shift": {"start": window.start, "end": window.end} if window else None,
            "is_enrolled": employee.face_templates.exists(),
            "can_enroll": employee.can_enroll,
            "has_consent": employee.has_consent,
            "consent_version": employee.consent_version,
        }


class ConsentTextSerializer(serializers.Serializer):
    version = serializers.IntegerField()
    text = serializers.CharField()


class GiveConsentSerializer(serializers.Serializer):
    version = serializers.IntegerField(help_text="Xodimga ko'rsatilgan rozilik matni versiyasi.")
