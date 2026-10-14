import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.urls import reverse


def test_health_returns_ok(client):
    response = client.get(reverse("health"))

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.django_db
def test_schema_available(client):
    response = client.get(reverse("schema"))

    assert response.status_code == 200


def test_docs_page_available(client):
    response = client.get(reverse("swagger-ui"))

    assert response.status_code == 200


@pytest.mark.django_db
def test_pgvector_extension_installed():
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
        assert cursor.fetchone() is not None


@pytest.mark.django_db
def test_user_username_must_be_normalized_phone():
    user = get_user_model()(username="+998 90 123 45 67", role="employee")
    user.set_password("x-strong-pass-123")

    with pytest.raises(ValidationError):
        user.full_clean()

    user.username = "998901234567"
    user.full_clean()


def test_configured_cache_backend_dependencies_installed():
    # Testlar locmem kesh ishlatadi (conftest), shuning uchun haqiqiy sozlamani alohida tekshiramiz:
    # RedisCache uchun `redis` paketi o'rnatilmagan bo'lsa, login/check-in prod'da 500 beradi.
    import importlib

    from config import settings as project_settings

    backend = project_settings.CACHES["default"]["BACKEND"]
    if backend.endswith("RedisCache"):
        importlib.import_module("redis")
