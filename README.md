# attendance-system-backend

Attendance — xodimlar davomati tizimining backend qismi: Django REST API va yuzni tanish servisi (`face_service`, FastAPI).
Xodim mobil ilovada selfi va GPS bilan "Keldim / Ketdim" qiladi, server ofis hududida ekanini va yuz mosligini tekshiradi.

## Tarkib

| Papka | Nima |
|---|---|
| `config/` | Django sozlamalari (`settings.py` — bitta fayl), URL'lar |
| `accounts/` | `User` modeli (login — telefon raqami), rollar |
| `organization/` | Filial, smena, xodim |
| `faces/` | Yuz shablonlari, enroll |
| `attendance/` | Davomat, check-in / check-out |
| `face_service/` | FastAPI yuz servisi (alohida Docker image, faqat ichki tarmoqda) |

## Talablar

- Python 3.12
- Docker + Docker Compose

## Ishga tushirish (Docker)

```bash
cp .env.example .env        # qiymatlarni o'zgartiring (DJANGO_SECRET_KEY, DB_PASSWORD, FACE_SERVICE_TOKEN)
docker compose up --build
```

- API: http://localhost:8000/api/v1/health/
- Swagger: http://localhost:8000/api/v1/docs/
- Django admin: http://localhost:8000/admin/
- Postgres hostdan: `localhost:5433`, Redis: `localhost:6380`
  (5432 / 6379 lokal o'rnatilgan PostgreSQL / Redis bilan to'qnashmasligi uchun)
- `face_service` tashqariga ochilmaydi — faqat `backend` konteyneri `http://face_service:8001` orqali murojaat qiladi.

## Lokal ishlab chiqish (venv)

```bash
python -m venv venv
venv\Scripts\activate          # Windows
# source venv/bin/activate     # Linux / macOS
pip install -r requirements.txt

docker compose up db redis     # faqat baza va Redis
python manage.py migrate
python manage.py createsuperuser   # username = telefon, masalan 998901234567
python manage.py runserver
```

`.env` da lokal uchun: `DB_HOST=localhost`, `DB_PORT=5433`, `REDIS_URL=redis://localhost:6380/0`.

## Testlar va lint

```bash
pytest
ruff check .
```

Testlar Postgres + pgvector talab qiladi (`docker compose up db`).

## Paketlar

- Backend: `requirements.txt` — `pip freeze` bilan pin qilingan to'liq ro'yxat.
- `face_service`: `face_service/requirements.in` — to'g'ridan-to'g'ri bog'liqliklar,
  `face_service/requirements.txt` — image ichida `pip freeze` bilan pin qilingan to'liq ro'yxat.

## Yo'l xaritasi

Butun tizim bo'yicha (backend, web panel, mobil ilova):

- ✅ **Poydevor** — Django API skeleti, yuz servisi, Docker, CI
- 🟡 **MVP** — ✅ ma'lumotlar modeli va admin · ⬜ yuzni tanish servisi · ⬜ check-in / check-out API · ⬜ mobil ilova · ⬜ bitta filialda pilot
- ⬜ **Ishonchlilik** — rasm bilan aldashdan himoya (liveness), yuk testi, xatolarni kuzatish
- ⬜ **Boshqaruv paneli** — HR va rahbarlar uchun web panel
- ⬜ **Avtomatlashtirish** — kelmaganlarni avtomatik belgilash, oylik Excel tabel, Telegram xabarlari
