"""Bir martalik `nonce` + tasodifiy harakat (liveness challenge).

Check-in/out'dan oldin server'dan olinadi, 90 s yashaydi, bir marta ishlatiladi. Server tasodifiy harakatni tanlaydi
(ko'zni yumib ochish, boshni chapga/o'ngga burish) — ilova kamerada shuni bajartiradi va so'rovda qaytaradi.

Himoya qiladi: eski so'rovni / oldindan tayyorlangan rasmni qayta yuborishdan, ilova orqali rasm bilan aldashdan.
Cheklov: harakat telefonda tekshiriladi — API'ga to'g'ridan-to'g'ri so'rovni to'xtatmaydi (bunga server tomonidagi
anti-spoof kerak).
"""

import secrets
from dataclasses import dataclass

from django.core.cache import cache

NONCE_TTL_SECONDS = 90
CHALLENGES = ("blink", "turn_left", "turn_right")


@dataclass(frozen=True)
class Challenge:
    nonce: str
    action: str


def _key(employee_id: int, nonce: str) -> str:
    return f"attendance:nonce:{employee_id}:{nonce}"


def issue_challenge(employee) -> Challenge:
    challenge = Challenge(nonce=secrets.token_urlsafe(24), action=secrets.choice(CHALLENGES))
    cache.set(_key(employee.pk, challenge.nonce), challenge.action, timeout=NONCE_TTL_SECONDS)
    return challenge


def consume_nonce(employee, nonce: str | None, action: str | None) -> bool:
    """Nonce yaroqli va harakat server bergani bilan bir xil bo'lsa True.

    Nonce har holda o'chiriladi — qayta ishlatib bo'lmaydi.
    """
    if not nonce or len(nonce) > 100:
        return False
    key = _key(employee.pk, nonce)
    # get() muddatni tekshiradi (har qanday kesh backend'ida); delete() esa kalit haqiqatan
    # o'chirilgandagina True — parallel ikki so'rovdan faqat bittasi o'tadi.
    expected = cache.get(key)
    if expected is None or not cache.delete(key):
        return False
    return action == expected
