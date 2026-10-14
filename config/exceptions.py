"""API xatolari yagona formatda: {"code": "...", "message": "o'zbekcha", "details": {...}}."""

from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler

MESSAGES = {
    "not_authenticated": "Tizimga kiring.",
    "authentication_failed": "Sessiya tugagan. Qayta kiring.",
    "token_not_valid": "Sessiya tugagan. Qayta kiring.",
    "permission_denied": "Bu amal uchun ruxsat yo'q.",
    "not_found": "Topilmadi.",
    "method_not_allowed": "Bu so'rov turi qo'llab-quvvatlanmaydi.",
    "throttled": "Juda ko'p urinish. {wait} soniyadan keyin qayta urinib ko'ring.",
    "validation_error": "Ma'lumotlar noto'g'ri.",
    "parse_error": "So'rovni o'qib bo'lmadi.",
    "unsupported_media_type": "So'rov formati noto'g'ri.",
}


class ApiError(exceptions.APIException):
    """View'dan aniq kod va xabar bilan qaytariladigan xato."""

    def __init__(self, code: str, message: str, status_code: int = status.HTTP_400_BAD_REQUEST, details=None):
        super().__init__(detail=message, code=code)
        self.status_code = status_code
        self.error_code = code
        self.message = message
        self.details = details or {}


def error_response(code: str, message: str, status_code: int, details=None, headers=None) -> Response:
    return Response({"code": code, "message": message, "details": details or {}}, status=status_code, headers=headers)


def api_exception_handler(exc, context):
    if isinstance(exc, ApiError):
        return error_response(exc.error_code, exc.message, exc.status_code, exc.details)

    response = exception_handler(exc, context)
    if response is None:
        return None

    if isinstance(exc, exceptions.ValidationError):
        return error_response("validation_error", MESSAGES["validation_error"], response.status_code, response.data)

    code = _code_of(exc, response)
    details = {}
    if isinstance(exc, exceptions.Throttled):
        details = {"wait": int(exc.wait or 0)}
    template = MESSAGES.get(code) or str(getattr(exc, "detail", "")) or code
    message = template.format(**details) if details else template
    return error_response(code, message, response.status_code, details, headers=_passthrough_headers(response))


def _code_of(exc, response) -> str:
    data = response.data if isinstance(response.data, dict) else {}
    if data.get("code") == "token_not_valid":
        return "token_not_valid"
    codes = exc.get_codes() if hasattr(exc, "get_codes") else None
    return codes if isinstance(codes, str) else getattr(exc, "default_code", "error")


def _passthrough_headers(response) -> dict:
    return {k: v for k, v in response.items() if k in ("Retry-After", "WWW-Authenticate", "Allow")}
