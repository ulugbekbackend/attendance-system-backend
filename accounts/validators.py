import re

from django.core.exceptions import ValidationError

RULES = (
    (re.compile(r"[a-z]"), "password_no_lower", "kamida bitta kichik harf (a–z)"),
    (re.compile(r"[A-Z]"), "password_no_upper", "kamida bitta katta harf (A–Z)"),
    (re.compile(r"\d"), "password_no_digit", "kamida bitta raqam (0–9)"),
)


class PasswordComplexityValidator:
    """Parolda kichik harf, katta harf va raqam bo'lishi shart (uzunlik — MinimumLengthValidator)."""

    def validate(self, password, user=None):
        missing = [(code, text) for pattern, code, text in RULES if not pattern.search(password)]
        if missing:
            raise ValidationError(
                [ValidationError(f"Parolda {text} bo'lishi kerak.", code=code) for code, text in missing]
            )

    def get_help_text(self):
        return "Parolda kichik harf, katta harf va raqam bo'lishi kerak."
