import uuid

from django.db import models
from pgvector.django import VectorField

EMBEDDING_DIMENSIONS = 512


def enroll_photo_path(instance, filename):
    # Fayl nomidan xodimni bilib bo'lmasin: faqat UUID.
    return f"faces/{uuid.uuid4().hex}.jpg"


class FaceTemplate(models.Model):
    employee = models.ForeignKey(
        "organization.Employee", on_delete=models.CASCADE, related_name="face_templates", verbose_name="xodim"
    )
    embedding = VectorField("embedding", dimensions=EMBEDDING_DIMENSIONS)
    model_name = models.CharField(
        "model", max_length=50, help_text="Embedding qaysi model bilan olingan (masalan buffalo_l)."
    )
    det_score = models.FloatField("aniqlash ishonchi")
    photo = models.ImageField("enroll rasmi", upload_to=enroll_photo_path, blank=True)
    created_at = models.DateTimeField("yaratilgan", auto_now_add=True)

    class Meta:
        verbose_name = "yuz shabloni"
        verbose_name_plural = "yuz shablonlari"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.employee} — {self.model_name} ({self.created_at:%Y-%m-%d})"
