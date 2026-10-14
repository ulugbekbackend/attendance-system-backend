import io

import numpy as np
from PIL import Image

from .conftest import TOKEN, make_face

AUTH = {"X-Internal-Token": TOKEN}


def jpeg_bytes(width=64, height=32, orientation=None):
    image = Image.new("RGB", (width, height), (255, 0, 0))
    # Chap yarmi qizil, o'ng yarmi ko'k — burilishni tekshirish uchun.
    image.paste((0, 0, 255), (width // 2, 0, width, height))
    buffer = io.BytesIO()
    exif = Image.Exif()
    if orientation:
        exif[0x0112] = orientation
    image.save(buffer, format="JPEG", exif=exif.tobytes())
    return buffer.getvalue()


def post_image(client, data, headers=AUTH):
    return client.post("/embed", files={"file": ("selfie.jpg", data, "image/jpeg")}, headers=headers)


def test_health_without_token(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_embed_requires_token(client):
    assert post_image(client, jpeg_bytes(), headers={}).status_code == 401
    assert post_image(client, jpeg_bytes(), headers={"X-Internal-Token": "wrong"}).status_code == 401


def test_embed_rejects_when_token_not_configured(client):
    from app.config import Settings, get_settings
    from app.main import app

    app.dependency_overrides[get_settings] = lambda: Settings(face_service_token="")

    assert post_image(client, jpeg_bytes(), headers={"X-Internal-Token": ""}).status_code == 401


def test_embed_success(client):
    response = post_image(client, jpeg_bytes())

    assert response.status_code == 200
    body = response.json()
    assert len(body["embedding"]) == 512
    assert abs(np.linalg.norm(body["embedding"]) - 1.0) < 1e-5
    assert body["det_score"] == 0.95
    assert body["model_name"] == "buffalo_l"
    assert body["bbox"] == [10.0, 20.0, 210.0, 220.0]


def test_no_face(client, analyzer):
    analyzer.faces = []

    response = post_image(client, jpeg_bytes())

    assert response.status_code == 422
    assert response.json()["code"] == "no_face"


def test_multiple_faces(client, analyzer):
    analyzer.faces = [make_face(), make_face()]

    assert post_image(client, jpeg_bytes()).json()["code"] == "multiple_faces"


def test_face_too_small(client, analyzer):
    analyzer.faces = [make_face(width=79)]

    assert post_image(client, jpeg_bytes()).json()["code"] == "face_too_small"


def test_invalid_image(client):
    response = post_image(client, b"this is not an image")

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_image"


def test_image_too_large(client):
    too_big = b"\xff" * (5 * 1024 * 1024 + 1)

    assert post_image(client, too_big).json()["code"] == "image_too_large"


def test_exif_orientation_is_applied(client, analyzer):
    # Orientation=6: rasm 90° burilgan saqlangan — o'qilganda tik (32x64) bo'lishi kerak.
    post_image(client, jpeg_bytes(width=64, height=32, orientation=6))

    image = analyzer.last_image
    assert image.shape[:2] == (64, 32)


def test_image_passed_as_bgr(client, analyzer):
    post_image(client, jpeg_bytes())

    # Chap tomondagi qizil piksel BGR'da (0, 0, 255) ga yaqin bo'lishi kerak.
    blue, green, red = analyzer.last_image[16, 5]
    assert red > 200 and blue < 60
