from django.conf import settings
from rest_framework import serializers

from .models import Attendance
from .nonce import CHALLENGES
from .services import Location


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


class EnrollInputSerializer(LocationInputSerializer):
    photos = serializers.ListField(
        child=serializers.ImageField(validators=[validate_photo_size]), min_length=3, max_length=5
    )


class NonceSerializer(serializers.Serializer):
    nonce = serializers.CharField()
    challenge = serializers.ChoiceField(choices=CHALLENGES, help_text="Kamerada bajarilishi kerak bo'lgan harakat.")
    expires_in = serializers.IntegerField(help_text="Soniya.")


class AttendanceSerializer(serializers.ModelSerializer):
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
        ]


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

    def validate(self, attrs):
        if attrs.get("date_from") and attrs.get("date_to") and attrs["date_from"] > attrs["date_to"]:
            raise serializers.ValidationError("`from` sanasi `to` dan keyin bo'lishi mumkin emas.")
        return attrs
