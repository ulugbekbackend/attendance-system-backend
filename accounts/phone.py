import re

UZ_PHONE_RE = re.compile(r"^998\d{9}$")


def normalize_phone(raw: str) -> str | None:
    """'+998 90 123-45-67', '90 123 45 67', '998901234567' -> '998901234567'. Noto'g'ri bo'lsa None."""
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 9:
        digits = "998" + digits
    return digits if UZ_PHONE_RE.match(digits) else None
