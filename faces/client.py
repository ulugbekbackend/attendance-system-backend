"""face_service uchun HTTP klient (faqat docker ichki tarmog'i, X-Internal-Token)."""

from dataclasses import dataclass

import httpx
from django.conf import settings

TIMEOUT_SECONDS = 10

# face_service 422 bilan qaytaradigan, rasmga bog'liq kutilgan rad etishlar.
REJECTION_CODES = {"no_face", "multiple_faces", "face_too_small", "invalid_image", "image_too_large"}


class FaceServiceError(Exception):
    """Servis ishlamayapti, tarmoq xatosi, token xato yoki kutilmagan javob."""


class FaceRejected(Exception):
    """Rasm qabul qilinmadi (yuz yo'q, bir nechta, kichik va h.k.)."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Embedding:
    vector: list[float]
    det_score: float
    model_name: str


def embed(image: bytes) -> Embedding:
    try:
        response = httpx.post(
            f"{settings.FACE_SERVICE_URL}/embed",
            files={"file": ("photo.jpg", image, "image/jpeg")},
            headers={"X-Internal-Token": settings.FACE_SERVICE_TOKEN},
            timeout=TIMEOUT_SECONDS,
        )
    except httpx.HTTPError as exc:
        raise FaceServiceError(f"face_service bilan aloqa yo'q: {exc}") from exc

    if response.status_code == 422:
        code = _json(response).get("code")
        if code in REJECTION_CODES:
            raise FaceRejected(code)
    if response.status_code != 200:
        raise FaceServiceError(f"face_service javobi {response.status_code}")

    body = _json(response)
    try:
        return Embedding(vector=body["embedding"], det_score=body["det_score"], model_name=body["model_name"])
    except KeyError as exc:
        raise FaceServiceError(f"face_service javobida maydon yo'q: {exc}") from exc


def _json(response: httpx.Response) -> dict:
    try:
        data = response.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}
