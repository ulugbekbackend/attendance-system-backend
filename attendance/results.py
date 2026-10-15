"""Check-in / check-out / enroll natijalari va foydalanuvchiga ko'rinadigan o'zbekcha xabarlar."""

from dataclasses import dataclass, field
from typing import Any

MESSAGES = {
    "ok": "Qayd etildi.",
    "pending_review": "Qayd etildi. Siz ofisdan tashqaridasiz — tekshiruvchi tasdiqlashi kutilmoqda.",
    "contract_number_required": (
        "Siz ofisdan {distance_m} m uzoqdasiz. Undiruv joyida bo'lsangiz, shartnoma raqamini kiriting."
    ),
    "mock_location": "Soxta lokatsiya aniqlandi. Lokatsiyani o'zgartiruvchi ilovalarni o'chiring.",
    "low_accuracy": "GPS aniqligi past ({accuracy} m). Ochiqroq joyga chiqib, qayta urinib ko'ring.",
    "out_of_range": "Ofisdan {distance_m} m uzoqdasiz (ruxsat etilgan: {radius_m} m).",
    "no_face": "Rasmda yuz topilmadi. Yuzingizni kameraga to'g'ri qarating.",
    "multiple_faces": "Rasmda bir nechta yuz bor. Kadrda faqat o'zingiz bo'ling.",
    "face_too_small": "Yuz juda kichik. Telefonni yaqinroq tuting.",
    "low_quality": "Rasm sifati past. Yorug'roq joyda qayta urinib ko'ring.",
    "invalid_image": "Rasmni o'qib bo'lmadi. Qayta urinib ko'ring.",
    "image_too_large": "Rasm hajmi juda katta.",
    "face_mismatch": "Yuz mos kelmadi.",
    "enroll_inconsistent": "Rasmlarda turli odamlar bor. Barcha rasmlarni o'zingiz tushing.",
    "enroll_not_allowed": "Yuzni ro'yxatdan o'tkazishga ruxsat yo'q. Menejerga murojaat qiling.",
    "no_consent": "Avval biometrik ma'lumotlardan foydalanishga rozilik bering.",
    "not_enrolled": "Yuzingiz ro'yxatdan o'tmagan. Menejerga murojaat qiling.",
    "inactive_employee": "Hisobingiz faol emas.",
    "not_work_day": "Bugun sizning ish kuningiz emas.",
    "outside_shift_window": "Hozir qayd etish vaqti emas (ruxsat etilgan vaqt: {opens}–{closes}).",
    "not_checked_in": "Bugun kelish qayd etilmagan.",
    "already_done": "Bugun kelish allaqachon qayd etilgan.",
    "invalid_nonce": "So'rov eskirgan. Qayta urinib ko'ring.",
    "spoof_detected": "Rasm haqiqiy emasga o'xshaydi. Kameraga o'zingiz qarang.",
    "face_service_error": "Yuzni tekshirish xizmati vaqtincha ishlamayapti. Birozdan keyin urinib ko'ring.",
}


def message_for(reason: str, details: dict[str, Any]) -> str:
    template = MESSAGES.get(reason, reason)
    try:
        return template.format(**details)
    except (KeyError, IndexError):
        return template


class Rejected(Exception):
    """Kutilgan rad etish: sabab kodi va xabar uchun tafsilotlar."""

    def __init__(self, reason: str, **details: Any):
        super().__init__(reason)
        self.reason = reason
        self.details = details


@dataclass
class Result:
    success: bool
    reason: str
    details: dict[str, Any] = field(default_factory=dict)
    attendance: Any = None

    @property
    def message(self) -> str:
        return message_for(self.reason, self.details)
