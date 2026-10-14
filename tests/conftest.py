import pytest

from faces import client as face_client
from faces.models import EMBEDDING_DIMENSIONS


@pytest.fixture(autouse=True)
def _media_root(settings, tmp_path):
    # Testlar haqiqiy media/ papkasiga fayl yozmasin.
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture(autouse=True)
def _locmem_cache(settings):
    # Testlar Redis'ga bog'liq bo'lmasin (nonce, throttling).
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    from django.core.cache import cache

    cache.clear()


def unit_vector(index: int) -> list[float]:
    vector = [0.0] * EMBEDDING_DIMENSIONS
    vector[index] = 1.0
    return vector


# Rasm baytlari -> "kim" (fake face_service uchun).
PERSON_A = b"photo-of-person-a"
PERSON_B = b"photo-of-person-b"
VECTORS = {PERSON_A: unit_vector(0), PERSON_B: unit_vector(1)}


class FakeFaceService:
    """faces.client.embed o'rnida: rasm baytiga qarab embedding yoki xato qaytaradi."""

    def __init__(self):
        self.reject_code = None
        self.error = False
        self.det_score = 0.9
        self.calls = 0

    def embed(self, image: bytes):
        self.calls += 1
        if self.error:
            raise face_client.FaceServiceError("down")
        if self.reject_code:
            raise face_client.FaceRejected(self.reject_code)
        return face_client.Embedding(vector=VECTORS[image], det_score=self.det_score, model_name="buffalo_l")


@pytest.fixture
def face_service(monkeypatch):
    fake = FakeFaceService()
    monkeypatch.setattr(face_client, "embed", fake.embed)
    return fake
