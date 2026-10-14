import itertools
import uuid

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction

from . import client as face_client
from .models import FaceTemplate

ENROLL_MIN_PHOTOS = 3
ENROLL_MAX_PHOTOS = 5


def delete_face_data(employee) -> int:
    """Xodimning barcha yuz shablonlari va enroll rasmlarini o'chiradi.

    Fayllar diskdan tranzaksiya muvaffaqiyatli tugagandan keyin o'chiriladi.
    O'chirilgan shablonlar sonini qaytaradi.
    """
    templates = list(FaceTemplate.objects.filter(employee=employee))
    photos = [(t.photo.storage, t.photo.name) for t in templates if t.photo]
    FaceTemplate.objects.filter(pk__in=[t.pk for t in templates]).delete()

    def _remove_files():
        for storage, name in photos:
            storage.delete(name)

    transaction.on_commit(_remove_files)
    return len(templates)


def enroll_employee(employee, photos: list[bytes], location):
    """Xodim yuzini ro'yxatdan o'tkazadi (3–5 rasm).

    Shartlar: faol, `can_enroll`, rozilik bor, **filial radiusida** (uyda boshqa odam yuzini yozdirib bo'lmasin),
    har rasm sifatli, rasmlar o'zaro bitta odamniki. Muvaffaqiyatda eski shablonlar almashtiriladi, `can_enroll=False`.
    """
    # Aylanma importdan qochish: attendance.services faces.client'ni import qiladi.
    from attendance.models import AttendanceAttempt
    from attendance.results import Rejected, Result
    from attendance.services import check_employee, record_attempt, verify_location

    kind = AttendanceAttempt.Kind.ENROLL
    ctx: dict = {}
    try:
        check_employee(employee)
        if not employee.can_enroll:
            raise Rejected("enroll_not_allowed")
        if not ENROLL_MIN_PHOTOS <= len(photos) <= ENROLL_MAX_PHOTOS:
            raise ValueError(f"{ENROLL_MIN_PHOTOS}–{ENROLL_MAX_PHOTOS} ta rasm kerak")
        verify_location(employee, location, ctx)

        embeddings = []
        for photo in photos:
            try:
                embedding = face_client.embed(photo)
            except face_client.FaceRejected as exc:
                raise Rejected(exc.code) from exc
            except face_client.FaceServiceError as exc:
                raise Rejected("face_service_error") from exc
            if embedding.det_score < settings.ENROLL_MIN_DET_SCORE:
                raise Rejected("low_quality")
            embeddings.append(embedding)

        if len({e.model_name for e in embeddings}) != 1:
            raise Rejected("face_service_error")
        # Embeddinglar L2-normallashtirilgan: skalyar ko'paytma = cosine o'xshashlik.
        min_similarity = min(
            sum(x * y for x, y in zip(a.vector, b.vector, strict=True))
            for a, b in itertools.combinations(embeddings, 2)
        )
        ctx["score"] = min_similarity
        if min_similarity < settings.ENROLL_MIN_SIMILARITY:
            raise Rejected("enroll_inconsistent", score=round(min_similarity, 3))

        with transaction.atomic():
            delete_face_data(employee)
            for photo, embedding in zip(photos, embeddings, strict=True):
                template = FaceTemplate(
                    employee=employee,
                    embedding=embedding.vector,
                    model_name=embedding.model_name,
                    det_score=embedding.det_score,
                )
                template.photo.save(f"{uuid.uuid4().hex}.jpg", ContentFile(photo), save=False)
                template.save()
            employee.can_enroll = False
            employee.save(update_fields=["can_enroll"])
    except Rejected as rejection:
        record_attempt(employee, kind, False, rejection.reason, location, ctx, photo=photos[0] if photos else None)
        return Result(False, rejection.reason, details=rejection.details)

    record_attempt(employee, kind, True, "ok", location, ctx)
    return Result(True, "ok")
