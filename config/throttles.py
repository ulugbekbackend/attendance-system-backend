from rest_framework.throttling import SimpleRateThrottle, UserRateThrottle


class LoginThrottle(SimpleRateThrottle):
    """Login: IP + telefon bo'yicha (brute-force himoyasi)."""

    scope = "login"

    def get_cache_key(self, request, view):
        from accounts.phone import normalize_phone

        phone = normalize_phone(str(request.data.get("phone", ""))) or "-"
        return self.cache_format % {"scope": self.scope, "ident": f"{self.get_ident(request)}:{phone}"}


class AttendanceThrottle(UserRateThrottle):
    scope = "attendance"


class EnrollThrottle(UserRateThrottle):
    scope = "enroll"
