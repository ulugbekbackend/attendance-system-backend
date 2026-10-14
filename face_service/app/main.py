"""Attendance — yuz servisi (FastAPI).

Faqat docker ichki tarmog'ida ishlaydi; har so'rov `X-Internal-Token` bilan.
"""

import secrets
from contextlib import asynccontextmanager
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from .config import Settings, get_settings
from .images import InvalidImageError, decode_image


class FaceError(Exception):
    """Rasm bo'yicha kutilgan rad etish: `422 {"code": ...}`."""

    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message


def load_analyzer(settings: Settings):
    from insightface.app import FaceAnalysis

    analyzer = FaceAnalysis(
        name=settings.face_model_name,
        root=settings.face_model_root,
        # buffalo_l dagi 5 ta modeldan faqat 2 tasi: jins/yosh va landmark modellari kerak emas.
        allowed_modules=["detection", "recognition"],
        providers=["CPUExecutionProvider"],
    )
    analyzer.prepare(ctx_id=-1, det_size=(settings.face_det_size, settings.face_det_size))
    return analyzer


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Model har worker'da bir marta yuklanadi. Testlarda analyzer oldindan o'rnatiladi.
    if getattr(app.state, "analyzer", None) is None:
        app.state.analyzer = load_analyzer(get_settings())
    yield


app = FastAPI(title="Attendance face_service", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


@app.exception_handler(FaceError)
async def face_error_handler(request: Request, exc: FaceError):
    return JSONResponse(status_code=422, content={"code": exc.code, "message": exc.message})


def require_token(
    settings: Annotated[Settings, Depends(get_settings)],
    x_internal_token: Annotated[str | None, Header()] = None,
) -> None:
    # Token sozlanmagan bo'lsa ham hamma so'rov rad etiladi (fail closed).
    expected = settings.face_service_token
    if not expected or not x_internal_token or not secrets.compare_digest(x_internal_token, expected):
        raise HTTPException(status_code=401, detail="unauthorized")


def get_analyzer(request: Request):
    return request.app.state.analyzer


async def read_limited(file: UploadFile, max_bytes: int) -> bytes:
    data = await file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise FaceError("image_too_large", f"Rasm hajmi {max_bytes // (1024 * 1024)} MB dan oshmasligi kerak.")
    if not data:
        raise FaceError("invalid_image", "Rasm bo'sh.")
    return data


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/embed", dependencies=[Depends(require_token)])
async def embed(
    file: UploadFile,
    settings: Annotated[Settings, Depends(get_settings)],
    analyzer: Annotated[Any, Depends(get_analyzer)],
):
    data = await read_limited(file, settings.face_max_upload_mb * 1024 * 1024)
    try:
        image = decode_image(data)
    except InvalidImageError as exc:
        raise FaceError("invalid_image", "Rasmni o'qib bo'lmadi.") from exc

    # Model CPU'da sinxron ishlaydi — event loop'ni bloklamaslik uchun threadpool'da.
    faces = await run_in_threadpool(analyzer.get, image)

    if not faces:
        raise FaceError("no_face", "Rasmda yuz topilmadi.")
    if len(faces) > 1:
        raise FaceError("multiple_faces", "Rasmda bir nechta yuz bor.")

    face = faces[0]
    x1, y1, x2, y2 = (float(v) for v in face.bbox)
    if x2 - x1 < settings.face_min_size_px:
        raise FaceError("face_too_small", "Yuz juda kichik — telefonni yaqinroq tuting.")

    return {
        # normed_embedding — L2-normallashtirilgan; cosine masofa to'g'ri ishlashi uchun.
        "embedding": [float(v) for v in face.normed_embedding],
        "det_score": float(face.det_score),
        "bbox": [x1, y1, x2, y2],
        "model_name": settings.face_model_name,
    }
