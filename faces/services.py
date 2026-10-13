from django.db import transaction

from .models import FaceTemplate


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
