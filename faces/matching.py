from django.conf import settings
from pgvector.django import CosineDistance

from .models import FaceTemplate


def best_match_score(employee, embedding) -> float | None:
    """Xodimning shu model bilan olingan shablonlari ichida eng yaqinining o'xshashligi (1 - cosine masofa).

    Shu model bilan shablon bo'lmasa — None (xodim enroll qilinmagan yoki model almashgan).
    """
    best = (
        FaceTemplate.objects.filter(employee=employee, model_name=embedding.model_name)
        .annotate(distance=CosineDistance("embedding", embedding.vector))
        .order_by("distance")
        .values_list("distance", flat=True)
        .first()
    )
    return None if best is None else 1.0 - float(best)


def is_match(score: float) -> bool:
    return score >= settings.FACE_MATCH_THRESHOLD
