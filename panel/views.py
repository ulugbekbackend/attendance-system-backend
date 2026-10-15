from datetime import timedelta

from django.db import transaction
from django.db.models import Count, Exists, Max, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import ConsentText
from attendance.models import AttendanceAttempt, OffsiteCheck, ReviewStatus
from attendance.services import AlreadyReviewed, review_offsite_check
from config.exceptions import ApiError
from faces.models import FaceTemplate
from organization.models import Branch, Employee, Holiday, Shift
from organization.services import activate_employee, close_enroll, deactivate_employee, open_enroll, reset_face

from .daily import STATUSES, daily_rows, summary
from .period import period_stats
from .permissions import (
    IsAdmin,
    IsAdminOrReadOnly,
    IsCollectorReviewer,
    IsPanelUser,
    can_review_offsite,
    is_admin,
    visible_branches,
    visible_employees,
)
from .serializers import (
    AttemptQuerySerializer,
    AttemptSerializer,
    DailyQuerySerializer,
    DailyRowSerializer,
    DailySummarySerializer,
    EmployeeCreateSerializer,
    EmployeeUpdateSerializer,
    HolidayQuerySerializer,
    OffsiteCheckQuerySerializer,
    OffsiteCheckSerializer,
    OffsiteCountSerializer,
    OffsiteRejectSerializer,
    OffsiteReviewSerializer,
    PanelBranchSerializer,
    PanelConsentTextSerializer,
    PanelEmployeeSerializer,
    PanelHolidaySerializer,
    PanelShiftSerializer,
    ProfileSerializer,
    SetPasswordSerializer,
    StatsQuerySerializer,
    StatsSummarySerializer,
    is_consent_locked,
    overdue_before,
)


class PanelPagination(PageNumberPagination):
    page_size = 50
    max_page_size = 200
    page_size_query_param = "page_size"


class ProfileView(APIView):
    """Panelga kirgan foydalanuvchi: rol va ko'rinadigan filiallar."""

    permission_classes = [IsPanelUser]

    @extend_schema(responses=ProfileSerializer)
    def get(self, request):
        user = request.user
        data = {
            "id": user.pk,
            "full_name": user.get_full_name() or user.username,
            "phone": user.username,
            "role": "admin" if is_admin(user) else user.role,
            "is_admin": is_admin(user),
            "can_review_collector_attendance": can_review_offsite(user),
            "branches": visible_branches(user).filter(is_active=True),
        }
        return Response(ProfileSerializer(data).data)


def _daily_scope(request):
    query = DailyQuerySerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    day = query.validated_data.get("date") or timezone.localdate()
    employees = visible_employees(request.user)
    if branch := query.validated_data.get("branch"):
        employees = employees.filter(branch_id=branch)
    return day, employees, query.validated_data.get("status")


DAILY_PARAMS = [
    OpenApiParameter("date", str, description="YYYY-MM-DD (standart: bugun)"),
    OpenApiParameter("branch", int, description="Filial ID"),
]


class DashboardView(APIView):
    permission_classes = [IsPanelUser]

    @extend_schema(parameters=DAILY_PARAMS, responses=DailySummarySerializer)
    def get(self, request):
        day, employees, _ = _daily_scope(request)
        return Response(DailySummarySerializer({"date": day, **summary(daily_rows(employees, day))}).data)


class DailyView(APIView):
    permission_classes = [IsPanelUser]

    @extend_schema(
        parameters=[*DAILY_PARAMS, OpenApiParameter("status", str, enum=STATUSES, description="Holat bo'yicha filtr")],
        responses=DailyRowSerializer(many=True),
    )
    def get(self, request):
        day, employees, status_filter = _daily_scope(request)
        rows = daily_rows(employees, day)
        if status_filter:
            rows = [row for row in rows if row.status == status_filter]
        return Response(DailyRowSerializer(rows, many=True).data)


class StatsSummaryView(APIView):
    """Davr statistikasi: jami va xodimlar bo'yicha (standart: joriy oy boshidan bugungacha, ko'pi bilan 62 kun)."""

    permission_classes = [IsPanelUser]

    @extend_schema(
        parameters=[
            OpenApiParameter("date_from", str, description="YYYY-MM-DD (standart: oy boshi)"),
            OpenApiParameter("date_to", str, description="YYYY-MM-DD (standart: bugun)"),
            OpenApiParameter("branch", int, description="Filial ID"),
        ],
        responses=StatsSummarySerializer,
    )
    def get(self, request):
        query = StatsQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data
        employees = visible_employees(request.user)
        if branch := params.get("branch"):
            employees = employees.filter(branch_id=branch)
        stats = period_stats(employees, params["date_from"], params["date_to"])
        return Response(StatsSummarySerializer(stats).data)


class AttemptViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """Urinishlar (standart: rad etilganlar, oxirgi 7 kun)."""

    permission_classes = [IsPanelUser]
    serializer_class = AttemptSerializer
    pagination_class = PanelPagination

    @extend_schema(
        parameters=[
            OpenApiParameter("success", bool, description="Standart: false (shubhali / rad etilganlar)"),
            OpenApiParameter("branch", int),
            OpenApiParameter("date_from", str, description="YYYY-MM-DD (standart: 7 kun oldin)"),
            OpenApiParameter("date_to", str, description="YYYY-MM-DD (standart: bugun)"),
            OpenApiParameter("reason", str),
        ]
    )
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):  # OpenAPI sxemasi yaratilmoqda
            return AttendanceAttempt.objects.none()
        query = AttemptQuerySerializer(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data
        today = timezone.localdate()
        date_to = params.get("date_to", today)
        date_from = params.get("date_from", date_to - timedelta(days=7))
        queryset = AttendanceAttempt.objects.filter(
            employee__in=visible_employees(self.request.user),
            success=params["success"],
            created_at__date__gte=date_from,
            created_at__date__lte=date_to,
        ).select_related("employee__user", "employee__branch")
        if branch := params.get("branch"):
            queryset = queryset.filter(employee__branch_id=branch)
        if reason := params.get("reason"):
            queryset = queryset.filter(reason=reason)
        return queryset.order_by("-created_at")


class EmployeeViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """Xodimlar: ro'yxat, qo'shish, tahrirlash va amallar. O'chirish yo'q — `deactivate`."""

    permission_classes = [IsPanelUser]
    pagination_class = PanelPagination
    http_method_names = ["get", "post", "patch"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Employee.objects.none()
        queryset = (
            visible_employees(self.request.user)
            .select_related("user", "branch", "shift")
            .annotate(
                is_enrolled=Exists(FaceTemplate.objects.filter(employee=OuterRef("pk"))),
            )
            .order_by("user__last_name", "user__first_name")
        )
        if self.action != "list":
            return queryset  # bitta xodim (faol bo'lmasa ham) — amallar va tafsilot uchun
        params = self.request.query_params
        if search := params.get("search", "").strip():
            queryset = queryset.filter(
                Q(user__first_name__icontains=search)
                | Q(user__last_name__icontains=search)
                | Q(user__username__icontains=search)
                | Q(position__icontains=search)
            )
        if branch := params.get("branch"):
            queryset = queryset.filter(branch_id=branch)
        if employee_type := params.get("type"):
            queryset = queryset.filter(employee_type=employee_type)
        if params.get("active", "true") != "all":
            queryset = queryset.filter(is_active=params.get("active", "true") == "true")
        return queryset

    def get_serializer_class(self):
        return {"create": EmployeeCreateSerializer, "partial_update": EmployeeUpdateSerializer}.get(
            self.action, PanelEmployeeSerializer
        )

    @extend_schema(
        parameters=[
            OpenApiParameter("search", str, description="Ism, familiya, telefon yoki lavozim"),
            OpenApiParameter("branch", int),
            OpenApiParameter("active", str, enum=["true", "false", "all"], description="Standart: true"),
            OpenApiParameter("type", str, enum=Employee.Type.values, description="Xodim turi"),
        ]
    )
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    def _detail(self, employee):
        return PanelEmployeeSerializer(self.get_queryset().get(pk=employee.pk)).data

    @extend_schema(request=EmployeeCreateSerializer, responses={201: PanelEmployeeSerializer})
    def create(self, request, *args, **kwargs):
        serializer = EmployeeCreateSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        employee = serializer.save()
        return Response(self._detail(employee), status=status.HTTP_201_CREATED)

    @extend_schema(request=EmployeeUpdateSerializer, responses=PanelEmployeeSerializer)
    def partial_update(self, request, *args, **kwargs):
        employee = self.get_object()
        serializer = EmployeeUpdateSerializer(employee, data=request.data, partial=True, context={"request": request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(self._detail(employee))

    def update(self, request, *args, **kwargs):
        raise ApiError("method_not_allowed", "PATCH ishlating.", status.HTTP_405_METHOD_NOT_ALLOWED)

    def _active_employee(self):
        employee = self.get_object()
        if not employee.is_active:
            raise ApiError("inactive_employee", "Xodim faol emas.", status.HTTP_409_CONFLICT)
        return employee

    @extend_schema(request=None, responses=PanelEmployeeSerializer)
    @action(detail=True, methods=["post"], url_path="open-enroll")
    def open_enroll(self, request, pk=None):
        employee = self._active_employee()
        open_enroll(employee)
        return Response(self._detail(employee))

    @extend_schema(request=None, responses=PanelEmployeeSerializer)
    @action(detail=True, methods=["post"], url_path="close-enroll")
    def close_enroll(self, request, pk=None):
        employee = self._active_employee()
        close_enroll(employee)
        return Response(self._detail(employee))

    @extend_schema(request=None, responses=PanelEmployeeSerializer)
    @action(detail=True, methods=["post"], url_path="reset-face")
    def reset_face(self, request, pk=None):
        employee = self._active_employee()
        reset_face(employee)
        return Response(self._detail(employee))

    @extend_schema(request=None, responses=PanelEmployeeSerializer)
    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        employee = self._active_employee()
        deactivate_employee(employee)
        return Response(self._detail(employee))

    @extend_schema(request=None, responses=PanelEmployeeSerializer)
    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        employee = self.get_object()
        if employee.is_active:
            raise ApiError("already_active", "Xodim allaqachon faol.", status.HTTP_409_CONFLICT)
        activate_employee(employee)
        return Response(self._detail(employee))

    @extend_schema(request=SetPasswordSerializer, responses={204: None})
    @action(detail=True, methods=["post"], url_path="set-password")
    def set_password(self, request, pk=None):
        employee = self._active_employee()
        serializer = SetPasswordSerializer(data=request.data, context={"employee": employee})
        serializer.is_valid(raise_exception=True)
        employee.user.set_password(serializer.validated_data["password"])
        employee.user.save(update_fields=["password"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class OffsiteCheckViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """Undiruvchilarning ofisdan tashqari Keldim/Ketdim'lari: ro'yxat, tasdiqlash, rad etish.

    Faqat admin va "undiruvchilar davomatini tasdiqlaydi" belgisi bor menejer (o'z filiallari).
    """

    permission_classes = [IsCollectorReviewer]
    serializer_class = OffsiteCheckSerializer
    pagination_class = PanelPagination

    def _scoped(self):
        return OffsiteCheck.objects.filter(attendance__employee__in=visible_employees(self.request.user))

    @extend_schema(
        parameters=[
            OpenApiParameter("status", str, enum=[*ReviewStatus.values, "all"], description="Standart: pending"),
            OpenApiParameter("branch", int),
            OpenApiParameter("date_from", str, description="YYYY-MM-DD"),
            OpenApiParameter("date_to", str, description="YYYY-MM-DD"),
        ]
    )
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return OffsiteCheck.objects.none()
        queryset = self._scoped().select_related(
            "attendance__employee__user", "attendance__employee__branch", "reviewed_by"
        )
        if self.action != "list":
            return queryset
        query = OffsiteCheckQuerySerializer(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data
        if params["status"] != "all":
            queryset = queryset.filter(status=params["status"])
        if branch := params.get("branch"):
            queryset = queryset.filter(attendance__employee__branch_id=branch)
        if date_from := params.get("date_from"):
            queryset = queryset.filter(attendance__date__gte=date_from)
        if date_to := params.get("date_to"):
            queryset = queryset.filter(attendance__date__lte=date_to)
        # Kutilayotganlar — eng eskisi tepada (navbat); qolganlari — yangisi tepada.
        return queryset.order_by("created_at" if params["status"] == ReviewStatus.PENDING else "-created_at")

    @extend_schema(responses=OffsiteCountSerializer)
    @action(detail=False, methods=["get"])
    def count(self, request):
        pending = self._scoped().filter(status=ReviewStatus.PENDING)
        data = {"pending": pending.count(), "overdue": pending.filter(created_at__lt=overdue_before()).count()}
        return Response(OffsiteCountSerializer(data).data)

    def _review(self, approve: bool, comment: str):
        check = self.get_object()
        try:
            review_offsite_check(check.pk, self.request.user, approve, comment)
        except AlreadyReviewed as exc:
            raise ApiError(
                "already_reviewed", "Bu qayd allaqachon ko'rib chiqilgan.", status.HTTP_409_CONFLICT
            ) from exc
        return Response(OffsiteCheckSerializer(self.get_queryset().get(pk=check.pk)).data)

    @extend_schema(request=OffsiteReviewSerializer, responses=OffsiteCheckSerializer)
    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        serializer = OffsiteReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return self._review(True, serializer.validated_data["comment"])

    @extend_schema(request=OffsiteRejectSerializer, responses=OffsiteCheckSerializer)
    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        serializer = OffsiteRejectSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return self._review(False, serializer.validated_data["comment"])


class BranchViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsAdminOrReadOnly]
    serializer_class = PanelBranchSerializer
    http_method_names = ["get", "post", "patch"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Branch.objects.none()
        return (
            visible_branches(self.request.user)
            .annotate(employee_count=Count("employees", filter=Q(employees__is_active=True)))
            .order_by("name")
        )


class ShiftViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsAdminOrReadOnly]
    serializer_class = PanelShiftSerializer
    http_method_names = ["get", "post", "patch"]

    def get_queryset(self):
        return (
            Shift.objects.prefetch_related("days")
            .annotate(employee_count=Count("employees", filter=Q(employees__is_active=True)))
            .order_by("name")
        )


class HolidayViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """Bayram kunlari: admin o'zgartiradi, menejer ko'radi (umumiy + o'z filiallari)."""

    permission_classes = [IsAdminOrReadOnly]
    serializer_class = PanelHolidaySerializer
    http_method_names = ["get", "post", "patch", "delete"]

    @extend_schema(
        parameters=[
            OpenApiParameter("year", int, description="Yil (standart: hammasi)"),
            OpenApiParameter("branch", int, description="Filial ID — shu filialniki va umumiylar"),
        ]
    )
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Holiday.objects.none()
        queryset = Holiday.objects.filter(
            Q(branch__isnull=True) | Q(branch__in=visible_branches(self.request.user))
        ).select_related("branch")
        if self.action == "list":
            query = HolidayQuerySerializer(data=self.request.query_params)
            query.is_valid(raise_exception=True)
            if year := query.validated_data.get("year"):
                queryset = queryset.filter(date__year=year)
            if branch := query.validated_data.get("branch"):
                queryset = queryset.filter(Q(branch__isnull=True) | Q(branch_id=branch))
        return queryset.order_by("date", "branch__name")


class ConsentTextViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """Biometrik rozilik matni versiyalari (faqat admin).

    Yangi versiya qoralama sifatida yaratiladi, keyin faollashtiriladi. Ishlatilgan versiya o'zgarmaydi.
    """

    permission_classes = [IsAdmin]
    serializer_class = PanelConsentTextSerializer
    http_method_names = ["get", "post", "patch", "delete"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return ConsentText.objects.none()
        accepted = (
            Employee.objects.filter(consent_version=OuterRef("version"))
            .order_by()
            .values("consent_version")
            .annotate(n=Count("pk"))
            .values("n")
        )
        return ConsentText.objects.annotate(accepted_count=Coalesce(Subquery(accepted[:1]), 0)).order_by("-version")

    def _locked_error(self):
        return ApiError(
            "consent_text_locked",
            "Bu matn ishlatilgan — o'zgartirib bo'lmaydi. Yangi versiya yarating.",
            status.HTTP_409_CONFLICT,
        )

    def perform_create(self, serializer):
        last = ConsentText.objects.aggregate(last=Max("version"))["last"] or 0
        serializer.save(version=last + 1, is_active=False)

    def perform_update(self, serializer):
        if is_consent_locked(serializer.instance):
            raise self._locked_error()
        serializer.save()

    def perform_destroy(self, instance):
        if is_consent_locked(instance):
            raise self._locked_error()
        instance.delete()

    @extend_schema(request=None, responses=PanelConsentTextSerializer)
    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        text = self.get_object()
        if is_consent_locked(text):
            raise ApiError(
                "consent_text_locked",
                "Bu matn faol yoki eskirgan — faqat yangi versiyani faollashtirish mumkin.",
                status.HTTP_409_CONFLICT,
            )
        with transaction.atomic():
            ConsentText.objects.filter(is_active=True).update(is_active=False)
            text.is_active = True
            text.save(update_fields=["is_active"])
        return Response(PanelConsentTextSerializer(self.get_queryset().get(pk=text.pk)).data)
