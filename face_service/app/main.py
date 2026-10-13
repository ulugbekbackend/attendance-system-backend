"""Attendance — yuz servisi (FastAPI).

Faqat docker ichki tarmog'ida ishlaydi. `/embed` va model yuklash keyin qo'shiladi.
"""

from fastapi import FastAPI

app = FastAPI(title="Attendance face_service", docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
