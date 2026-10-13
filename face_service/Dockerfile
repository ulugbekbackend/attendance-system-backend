FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# insightface `opencv-python` (to'liq) ni ham tortadi — unga libGL/glib kerak.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

# buffalo_l modeli image build vaqtida yuklanadi
# (model litsenziyasi masalasi hal bo'lgandan keyin).

COPY app ./app

RUN useradd --create-home --uid 1000 appuser
USER appuser

EXPOSE 8001
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001", "--workers", "3"]
