from django.contrib.auth import authenticate
from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from config.exceptions import ApiError
from config.throttles import LoginThrottle
from faces.services import delete_face_data

from .models import ConsentText
from .permissions import IsEmployee
from .serializers import (
    ConsentTextSerializer,
    GiveConsentSerializer,
    LoginSerializer,
    LogoutSerializer,
    MeSerializer,
    TokenPairSerializer,
)


class LoginView(APIView):
    """Telefon + parol → JWT. O'zini ro'yxatdan o'tkazish yo'q: login/parolni menejer beradi."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [LoginThrottle]

    @extend_schema(request=LoginSerializer, responses=TokenPairSerializer)
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = authenticate(
            request, username=serializer.validated_data["phone"], password=serializer.validated_data["password"]
        )
        if user is None:
            raise ApiError("invalid_credentials", "Telefon raqami yoki parol noto'g'ri.", status.HTTP_401_UNAUTHORIZED)
        refresh = RefreshToken.for_user(user)
        return Response({"access": str(refresh.access_token), "refresh": str(refresh)})


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=LogoutSerializer, responses={204: None})
    def post(self, request):
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            token = RefreshToken(serializer.validated_data["refresh"])
            if str(token.get("user_id")) != str(request.user.pk):
                raise TokenError("boshqa foydalanuvchi tokeni")
            token.blacklist()
        except TokenError as exc:
            raise ApiError("token_not_valid", "Token yaroqsiz.", status.HTTP_400_BAD_REQUEST) from exc
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    permission_classes = [IsEmployee]

    @extend_schema(responses=MeSerializer)
    def get(self, request):
        now = timezone.now()
        employee = request.user.employee
        return Response(MeSerializer(MeSerializer.build(employee, now, timezone.localdate(now))).data)


class ConsentTextView(APIView):
    """Faol rozilik matni — ilova shuni ko'rsatadi."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses=ConsentTextSerializer)
    def get(self, request):
        text = ConsentText.objects.filter(is_active=True).first()
        if text is None:
            raise ApiError("consent_text_missing", "Rozilik matni hali kiritilmagan.", status.HTTP_404_NOT_FOUND)
        return Response(ConsentTextSerializer(text).data)


class MyConsentView(APIView):
    permission_classes = [IsEmployee]

    @extend_schema(request=GiveConsentSerializer, responses={204: None})
    def post(self, request):
        serializer = GiveConsentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        active = ConsentText.objects.filter(is_active=True).first()
        if active is None or active.version != serializer.validated_data["version"]:
            # Xodim eski matnga rozi bo'lgan bo'lsa — yangisini ko'rsatish kerak.
            raise ApiError("consent_version_mismatch", "Rozilik matni yangilangan. Qayta o'qib chiqing.")
        employee = request.user.employee
        employee.consent_given_at = timezone.now()
        employee.consent_version = active.version
        employee.save(update_fields=["consent_given_at", "consent_version"])
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(responses={204: None})
    def delete(self, request):
        """Rozilikni qaytarib olish: yuz ma'lumotlari darhol o'chadi, check-in to'xtaydi, tarix qoladi."""
        employee = request.user.employee
        with transaction.atomic():
            delete_face_data(employee)
            employee.consent_given_at = None
            employee.consent_version = None
            employee.save(update_fields=["consent_given_at", "consent_version"])
        return Response(status=status.HTTP_204_NO_CONTENT)
