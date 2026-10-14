# --- base: kutubxonalar (model yo'q) ---
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# insightface `opencv-python` (to'liq) ni tortadi — unga libGL/glib kerak.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY app ./app

# --- test: model yuklanmaydi, insightface mock qilinadi ---
FROM base AS test
COPY requirements-dev.txt .
RUN pip install -r requirements-dev.txt
COPY pytest.ini .
COPY tests ./tests
CMD ["pytest", "-q"]

# --- runtime: model image build vaqtida yuklanadi (ishga tushganda internet kerak emas) ---
FROM base AS runtime
ARG FACE_MODEL_NAME=buffalo_l
ENV FACE_MODEL_NAME=${FACE_MODEL_NAME} \
    FACE_MODEL_ROOT=/opt/insightface
COPY download_model.py .
RUN python download_model.py "${FACE_MODEL_NAME}" /opt/insightface && rm download_model.py

RUN useradd --create-home --uid 1000 appuser
USER appuser

EXPOSE 8001
# Worker soni: FACE_SERVICE_WORKERS (har worker modelni alohida yuklaydi, ~0.5–1 GB RAM). exec — SIGTERM uvicorn'ga yetadi.
ENV FACE_SERVICE_WORKERS=3
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port 8001 --workers ${FACE_SERVICE_WORKERS}"]
