"""Bir martalik `nonce`: check-in/out'dan oldin server'dan olinadi, 60 s yashaydi, bir marta ishlatiladi.

Eski so'rovni yoki oldindan tayyorlangan rasmni keyinroq yuborishdan himoya qiladi.
"""

import secrets

from django.core.cache import cache

NONCE_TTL_SECONDS = 60


def _key(employee_id: int, nonce: str) -> str:
    return f"attendance:nonce:{employee_id}:{nonce}"


def issue_nonce(employee) -> str:
    nonce = secrets.token_urlsafe(24)
    cache.set(_key(employee.pk, nonce), 1, timeout=NONCE_TTL_SECONDS)
    return nonce


def consume_nonce(employee, nonce: str | None) -> bool:
    """Nonce yaroqli bo'lsa True va uni o'chiradi (qayta ishlatib bo'lmaydi)."""
    if not nonce or len(nonce) > 100:
        return False
    key = _key(employee.pk, nonce)
    # get() muddatni tekshiradi (har qanday kesh backend'ida); delete() esa kalit haqiqatan
    # o'chirilgandagina True — parallel ikki so'rovdan faqat bittasi o'tadi.
    if cache.get(key) is None:
        return False
    return bool(cache.delete(key))
