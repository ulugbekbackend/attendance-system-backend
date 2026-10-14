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


def tiny_jpeg(color) -> bytes:
    import io

    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), color).save(buffer, format="JPEG")
    return buffer.getvalue()


# Rasm baytlari -> "kim" (fake face_service uchun). Haqiqiy JPEG — API'dagi ImageField tekshiruvidan o'tadi.
PERSON_A = tiny_jpeg((200, 30, 30))
PERSON_B = tiny_jpeg((30, 30, 200))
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
