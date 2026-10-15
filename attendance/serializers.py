from django.conf import settings
from rest_framework import serializers

from .models import Attendance
from .nonce import CHALLENGES
from .services import Location, normalize_contract_number
from .stats import worked_minutes_of


def validate_photo_size(photo):
    limit = settings.MAX_PHOTO_UPLOAD_MB * 1024 * 1024
    if photo.size > limit:
        raise serializers.ValidationError(f"Rasm hajmi {settings.MAX_PHOTO_UPLOAD_MB} MB dan oshmasligi kerak.")
    return photo


class LocationInputSerializer(serializers.Serializer):
    lat = serializers.FloatField(min_value=-90, max_value=90)
    lng = serializers.FloatField(min_value=-180, max_value=180)
    accuracy = serializers.FloatField(min_value=0, help_text="GPS aniqligi, metr.")
    is_mock = serializers.BooleanField(help_text="Android `Position.isMocked`.")

    def to_location(self) -> Location:
        data = self.validated_data
        return Location(lat=data["lat"], lng=data["lng"], accuracy=data["accuracy"], is_mock=data["is_mock"])


class CheckInputSerializer(LocationInputSerializer):
    """Check-in / check-out so'rovi. Vaqt maydoni YO'Q — vaqt faqat server'da olinadi."""

    photo = serializers.ImageField(validators=[validate_photo_size])
    nonce = serializers.CharField(max_length=100)
    challenge = serializers.ChoiceField(choices=CHALLENGES, help_text="challenge/ javobidagi harakat (bajarilgan).")
    contract_number = serializers.CharField(
        max_length=50,
        required=False,
        allow_blank=True,
        default="",
        help_text="Undiruvchi ofisdan tashqarida bo'lsa majburiy (masalan HN12345). Ofisda e'tiborga olinmaydi.",
    )

    def validate_contract_number(self, value):
        return normalize_contract_number(value)


class EnrollInputSerializer(LocationInputSerializer):
    photos = serializers.ListField(
        child=serializers.ImageField(validators=[validate_photo_size]), min_length=3, max_length=5
    )


class NonceSerializer(serializers.Serializer):
    nonce = serializers.CharField()
    challenge = serializers.ChoiceField(choices=CHALLENGES, help_text="Kamerada bajarilishi kerak bo'lgan harakat.")
    expires_in = serializers.IntegerField(help_text="Soniya.")


class AttendanceSerializer(serializers.ModelSerializer):
    check_in_distance_m = serializers.SerializerMethodField(help_text="Kelishda filialgacha masofa, metr.")
    check_out_distance_m = serializers.SerializerMethodField(help_text="Ketishda filialgacha masofa, metr.")
    worked_minutes = serializers.SerializerMethodField(help_text="Kelish va ketish orasidagi vaqt, daqiqa.")

    class Meta:
        model = Attendance
        fields = [
            "id",
            "date",
            "status",
            "expected_start",
            "expected_end",
            "check_in_at",
            "check_in_status",
            "late_minutes",
            "check_out_at",
            "check_out_status",
            "early_leave_minutes",
            "overtime_minutes",
            "check_in_distance_m",
            "check_out_distance_m",
            "worked_minutes",
            "check_in_review",
            "check_out_review",
        ]

    def get_check_in_distance_m(self, obj) -> int | None:
        return None if obj.check_in_distance_m is None else round(obj.check_in_distance_m)

    def get_check_out_distance_m(self, obj) -> int | None:
        return None if obj.check_out_distance_m is None else round(obj.check_out_distance_m)

    def get_worked_minutes(self, obj) -> int | None:
        return worked_minutes_of(obj)


class ResultSerializer(serializers.Serializer):
    code = serializers.CharField()
    message = serializers.CharField()
    attendance = AttendanceSerializer()


class TodaySerializer(serializers.Serializer):
    server_time = serializers.DateTimeField()
    date = serializers.DateField()
    shift_start = serializers.DateTimeField(allow_null=True)
    shift_end = serializers.DateTimeField(allow_null=True)
    attendance = AttendanceSerializer(allow_null=True)


class HistoryQuerySerializer(serializers.Serializer):
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    filter = serializers.ChoiceField(choices=["on_time", "late"], required=False)

    def validate(self, attrs):
        if attrs.get("date_from") and attrs.get("date_to") and attrs["date_from"] > attrs["date_to"]:
            raise serializers.ValidationError("`from` sanasi `to` dan keyin bo'lishi mumkin emas.")
        return attrs


class StatsQuerySerializer(serializers.Serializer):
    month = serializers.RegexField(r"^\d{4}-(0[1-9]|1[0-2])$", required=False, help_text="YYYY-MM (standart: joriy oy)")


class MonthlyStatsSerializer(serializers.Serializer):
    month = serializers.CharField()
    date_from = serializers.DateField()
    date_to = serializers.DateField()
    days_present = serializers.IntegerField(help_text="Kelgan (ish) kunlar")
    on_time = serializers.IntegerField()
    late = serializers.IntegerField()
    late_minutes = serializers.IntegerField()
    worked_minutes = serializers.IntegerField()
    discipline_percent = serializers.IntegerField(allow_null=True, help_text="O'z vaqtida / kelgan kunlar, %")
