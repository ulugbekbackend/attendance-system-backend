"""Attendance — Django sozlamalari.

Bitta fayl: dev va prod farqi faqat `.env` orqali (python-decouple).
"""

from datetime import timedelta
from pathlib import Path

from decouple import Csv, config

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = config("DJANGO_SECRET_KEY")
DEBUG = config("DJANGO_DEBUG", default=False, cast=bool)
ALLOWED_HOSTS = config("DJANGO_ALLOWED_HOSTS", default="localhost,127.0.0.1", cast=Csv())
# HTTPS domen orqali admin/forma POST uchun (masalan https://api.misol.uz).
CSRF_TRUSTED_ORIGINS = config("DJANGO_CSRF_TRUSTED_ORIGINS", default="", cast=Csv())

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # third-party
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "drf_spectacular",
    "corsheaders",
    # local
    "accounts",
    "organization",
    "faces",
    "attendance",
    "panel",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": config("DB_NAME"),
        "USER": config("DB_USER"),
        "PASSWORD": config("DB_PASSWORD"),
        "HOST": config("DB_HOST", default="localhost"),
        "PORT": config("DB_PORT", default=5432, cast=int),
    }
}

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": config("REDIS_URL", default="redis://localhost:6379/0"),
    }
}

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
    # Kichik + katta harf + raqam (panel va Django admin'da parol berishda tekshiriladi).
    {"NAME": "accounts.validators.PasswordComplexityValidator"},
]

LANGUAGE_CODE = "uz"
TIME_ZONE = config("TIME_ZONE", default="Asia/Tashkent")
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- DRF ---
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "config.exceptions.api_exception_handler",
    # Hozircha hamma blok ko'pi bilan 60 s (qaror 2026-10-14; keyin qayta ko'riladi).
    "DEFAULT_THROTTLE_RATES": {
        "login": "5/min",
        "attendance": "5/min",
        "enroll": "3/min",
    },
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=30),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=30),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Attendance API",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    # So'rov tanasi uchun alohida komponentlar (faqat o'qiladigan maydonlarsiz) — frontend tiplari to'g'ri chiqadi.
    "COMPONENT_SPLIT_REQUEST": True,
    # Bir xil choices bir nechta serializer/modelda — bitta nom bilan (frontend tiplari barqaror).
    "ENUM_NAME_OVERRIDES": {
        "EmployeeTypeEnum": "organization.models.Employee.Type",
        "ReviewStatusEnum": "attendance.models.ReviewStatus",
    },
}

CORS_ALLOWED_ORIGINS = config("CORS_ALLOWED_ORIGINS", default="", cast=Csv())

# --- Loyiha sozlamalari ---
FACE_SERVICE_URL = config("FACE_SERVICE_URL", default="http://face_service:8001")
FACE_SERVICE_TOKEN = config("FACE_SERVICE_TOKEN", default="")
FACE_MATCH_THRESHOLD = config("FACE_MATCH_THRESHOLD", default=0.5, cast=float)
GPS_MAX_ACCURACY_M = config("GPS_MAX_ACCURACY_M", default=50, cast=int)
CHECK_IN_EARLY_MINUTES = config("CHECK_IN_EARLY_MINUTES", default=120, cast=int)
CHECK_OUT_LATE_MINUTES = config("CHECK_OUT_LATE_MINUTES", default=240, cast=int)
ENROLL_MIN_SIMILARITY = config("ENROLL_MIN_SIMILARITY", default=0.6, cast=float)
ENROLL_MIN_DET_SCORE = config("ENROLL_MIN_DET_SCORE", default=0.7, cast=float)
ATTENDANCE_PHOTO_RETENTION_DAYS = config("ATTENDANCE_PHOTO_RETENTION_DAYS", default=30, cast=int)
# Prod: rasmlar Nginx `internal` location orqali (X-Accel-Redirect); dev: Django o'zi beradi.
PROTECTED_MEDIA_X_ACCEL = config("PROTECTED_MEDIA_X_ACCEL", default=False, cast=bool)
PROTECTED_MEDIA_PREFIX = "/protected-media/"
MAX_PHOTO_UPLOAD_MB = 5
