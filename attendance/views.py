import mimetypes
from datetime import timedelta

from django.conf import settings
from django.http import FileResponse, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.generics import ListAPIView
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsEmployee, can_view_employee_data
from config.exceptions import ApiError, error_response
from config.throttles import AttendanceThrottle
from faces.models import FaceTemplate

from .models import Attendance, AttendanceAttempt
from .nonce import NONCE_TTL_SECONDS, issue_challenge
from .serializers import (
    AttendanceSerializer,
    CheckInputSerializer,
    HistoryQuerySerializer,
    MonthlyStatsSerializer,
    NonceSerializer,
    ResultSerializer,
    StatsQuerySerializer,
    TodaySerializer,
)
from .services import Submission, perform_check_in, perform_check_out
from .shifts import get_shift_window
from .stats import monthly_stats


def result_response(result) -> Response:
    """Servis natijasi → HTTP. Rad etish: 422 + yagona xato formati."""
    if not result.success:
        return error_response(result.reason, result.message, status.HTTP_422_UNPROCESSABLE_ENTITY, result.details)
    return Response(
        {"code": result.reason, "message": result.message, "attendance": AttendanceSerializer(result.attendance).data}
    )


class ChallengeView(APIView):
    """Check-in / check-out'dan oldin: bir martalik nonce va tasodifiy harakat."""

    permission_classes = [IsEmployee]

    @extend_schema(request=None, responses=NonceSerializer)
    def post(self, request):
        challenge = issue_challenge(request.user.employee)
        return Response({"nonce": challenge.nonce, "challenge": challenge.action, "expires_in": NONCE_TTL_SECONDS})


class _CheckView(APIView):
    permission_classes = [IsEmployee]
    parser_classes = [MultiPartParser]
    throttle_classes = [AttendanceThrottle]
    perform = None

    @extend_schema(request={"multipart/form-data": CheckInputSerializer}, responses=ResultSerializer)
    def post(self, request):
        serializer = CheckInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        submission = Submission(
            photo=serializer.validated_data["photo"].read(),
            location=serializer.to_location(),
            nonce=serializer.validated_data["nonce"],
            challenge=serializer.validated_data["challenge"],
            contract_number=serializer.validated_data["contract_number"],
        )
        return result_response(type(self).perform(request.user.employee, submission))


class CheckInView(_CheckView):
    perform = staticmethod(perform_check_in)


class CheckOutView(_CheckView):
    perform = staticmethod(perform_check_out)


class TodayView(APIView):
    permission_classes = [IsEmployee]

    @extend_schema(responses=TodaySerializer)
    def get(self, request):
        employee = request.user.employee
        now = timezone.now()
        today = timezone.localdate(now)
        window = get_shift_window(employee, today)
        attendance = Attendance.objects.filter(employee=employee, date=today).first()
        data = {
            "server_time": now,
            "date": today,
            "shift_start": window.start if window else None,
            "shift_end": window.end if window else None,
            "attendance": attendance,
        }
        return Response(TodaySerializer(data).data)


class HistoryPagination(PageNumberPagination):
    page_size = 31
    max_page_size = 100
    page_size_query_param = "page_size"


class HistoryView(ListAPIView):
    """Xodimning o'z davomat tarixi (faqat o'ziniki)."""

    permission_classes = [IsEmployee]
    serializer_class = AttendanceSerializer
    pagination_class = HistoryPagination

    @extend_schema(
        parameters=[
            OpenApiParameter("from", str, description="YYYY-MM-DD (standart: 30 kun oldin)"),
            OpenApiParameter("to", str, description="YYYY-MM-DD (standart: bugun)"),
            OpenApiParameter(
                "filter", str, enum=["on_time", "late"], description="Faqat o'z vaqtida / kechikkan kunlar"
            ),
        ]
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        params = {
            "date_from": self.request.query_params.get("from"),
            "date_to": self.request.query_params.get("to"),
            "filter": self.request.query_params.get("filter"),
        }
        query = HistoryQuerySerializer(data={k: v for k, v in params.items() if v})
        query.is_valid(raise_exception=True)
        today = timezone.localdate()
        date_to = query.validated_data.get("date_to", today)
        date_from = query.validated_data.get("date_from", date_to - timedelta(days=30))
        queryset = Attendance.objects.filter(
            employee=self.request.user.employee, date__gte=date_from, date__lte=date_to
        ).order_by("-date")
        if status_filter := query.validated_data.get("filter"):
            queryset = queryset.filter(check_in_status=status_filter)
        return queryset


class StatsView(APIView):
    """Xodimning oylik ko'rsatkichlari (standart: server bo'yicha joriy oy)."""

    permission_classes = [IsEmployee]

    @extend_schema(
        parameters=[OpenApiParameter("month", str, description="YYYY-MM (standart: joriy oy)")],
        responses=MonthlyStatsSerializer,
    )
    def get(self, request):
        month = request.query_params.get("month")
        query = StatsQuerySerializer(data={"month": month} if month else {})
        query.is_valid(raise_exception=True)
        if month := query.validated_data.get("month"):
            year, month_number = map(int, month.split("-"))
        else:
            today = timezone.localdate()
            year, month_number = today.year, today.month
        return Response(MonthlyStatsSerializer(monthly_stats(request.user.employee, year, month_number)).data)


PHOTO_SOURCES = {
    "check-in": (Attendance, "check_in_photo"),
    "check-out": (Attendance, "check_out_photo"),
    "attempt": (AttendanceAttempt, "photo"),
    "enroll": (FaceTemplate, "photo"),
}


class PhotoView(APIView):
    """Biometrik rasm — faqat admin va shu filial menejeri. `/media/` ochiq berilmaydi."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses={(200, "image/jpeg"): bytes})
    def get(self, request, kind, pk):
        if kind not in PHOTO_SOURCES:
            raise ApiError("not_found", "Topilmadi.", status.HTTP_404_NOT_FOUND)
        model, field = PHOTO_SOURCES[kind]
        obj = get_object_or_404(model.objects.select_related("employee"), pk=pk)
        if not can_view_employee_data(request.user, obj.employee):
            raise ApiError("permission_denied", "Bu rasmni ko'rishga ruxsat yo'q.", status.HTTP_403_FORBIDDEN)
        photo = getattr(obj, field)
        if not photo:
            raise ApiError("not_found", "Rasm yo'q yoki saqlash muddati tugagan.", status.HTTP_404_NOT_FOUND)

        content_type = mimetypes.guess_type(photo.name)[0] or "image/jpeg"
        if settings.PROTECTED_MEDIA_X_ACCEL:
            response = HttpResponse(content_type=content_type)
            response["X-Accel-Redirect"] = settings.PROTECTED_MEDIA_PREFIX + photo.name
        else:
            response = FileResponse(photo.open("rb"), content_type=content_type)
        response["Cache-Control"] = "private, no-store"
        return response
