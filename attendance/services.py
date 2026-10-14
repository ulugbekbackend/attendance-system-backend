"""Check-in / check-out mantig'i. View'lar yupqa — hamma qaror shu yerda.

Vaqt FAQAT server vaqti (`timezone.now()`); mijoz yuborgan vaqt ishlatilmaydi.
Har urinish (muvaffaqiyatli ham) `AttendanceAttempt` ga yoziladi; rad etilganlarida rasm dalil sifatida saqlanadi.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.utils import timezone

from faces import client as face_client
from faces.matching import best_match_score, is_match

from .geo import haversine_m
from .models import Attendance, AttendanceAttempt
from .nonce import consume_nonce
from .results import Rejected, Result
from .shifts import get_shift_window


@dataclass(frozen=True)
class Location:
    lat: float
    lng: float
    accuracy: float | None
    is_mock: bool


@dataclass(frozen=True)
class Submission:
    photo: bytes
    location: Location
    nonce: str | None
    challenge: str | None = None  # telefonda bajarilgan harakat (server bergani bilan solishtiriladi)


# --- Tekshiruvlar ---


def check_employee(employee) -> None:
    if not employee.is_active:
        raise Rejected("inactive_employee")
    if not employee.has_consent:
        raise Rejected("no_consent")


def verify_location(employee, location: Location, ctx: dict | None = None) -> float:
    """Filialgacha masofani qaytaradi yoki rad etadi. `ctx` ga log uchun masofa yoziladi."""
    if location.is_mock:
        raise Rejected("mock_location")
    if location.accuracy is None or location.accuracy > settings.GPS_MAX_ACCURACY_M:
        raise Rejected("low_accuracy", accuracy=_round(location.accuracy))
    branch = employee.branch
    distance = haversine_m(location.lat, location.lng, branch.lat, branch.lng)
    if ctx is not None:
        ctx["distance_m"] = distance
    if distance > branch.radius_m:
        raise Rejected("out_of_range", distance_m=_round(distance), radius_m=branch.radius_m)
    return distance


def verify_face(employee, photo: bytes, ctx: dict | None = None) -> float:
    """Yuz moslik bahosini (0..1) qaytaradi yoki rad etadi. `ctx` ga log uchun baho yoziladi."""
    try:
        embedding = face_client.embed(photo)
    except face_client.FaceRejected as exc:
        raise Rejected(exc.code) from exc
    except face_client.FaceServiceError as exc:
        raise Rejected("face_service_error") from exc

    score = best_match_score(employee, embedding)
    if score is None:
        raise Rejected("not_enrolled")
    if ctx is not None:
        ctx["score"] = score
    if not is_match(score):
        raise Rejected("face_mismatch", score=round(score, 3))
    return score


def _verify_submission(employee, submission: Submission, ctx: dict) -> tuple[float, float]:
    if not consume_nonce(employee, submission.nonce, submission.challenge):
        raise Rejected("invalid_nonce")
    distance = verify_location(employee, submission.location, ctx)
    score = verify_face(employee, submission.photo, ctx)
    return distance, score


# --- Check-in ---


def perform_check_in(employee, submission: Submission) -> Result:
    now = timezone.now()
    ctx: dict = {}
    try:
        check_employee(employee)
        window = get_shift_window(employee, timezone.localdate(now))
        if window is None:
            raise Rejected("not_work_day")
        opens = window.start - timedelta(minutes=settings.CHECK_IN_EARLY_MINUTES)
        if not opens <= now <= window.end:
            raise Rejected("outside_shift_window", opens=_hm(opens), closes=_hm(window.end))
        if Attendance.objects.filter(employee=employee, date=window.date).exists():
            raise Rejected("already_done")

        distance, score = _verify_submission(employee, submission, ctx)

        late = now > window.start + timedelta(minutes=window.grace_minutes)
        try:
            with transaction.atomic():
                attendance = Attendance(
                    employee=employee,
                    date=window.date,
                    expected_start=window.start,
                    expected_end=window.end,
                    status=Attendance.Status.PRESENT,
                    check_in_at=now,
                    check_in_status=Attendance.CheckInStatus.LATE if late else Attendance.CheckInStatus.ON_TIME,
                    # Kechikish ish boshlanishidan hisoblanadi; grace faqat "kechikdi" chegarasi.
                    late_minutes=_minutes(now - window.start) if late else 0,
                    check_in_distance_m=distance,
                    check_in_score=score,
                )
                attendance.check_in_photo.save(_photo_name(), ContentFile(submission.photo), save=False)
                attendance.save()
        except IntegrityError as exc:
            # Tugma ikki marta bosilgan: parallel so'rov allaqachon yozib bo'ldi. Yozilgan faylni tozalaymiz.
            attendance.check_in_photo.storage.delete(attendance.check_in_photo.name)
            raise Rejected("already_done") from exc
    except Rejected as rejection:
        return _reject(employee, AttendanceAttempt.Kind.CHECK_IN, rejection, submission, ctx)

    record_attempt(employee, AttendanceAttempt.Kind.CHECK_IN, True, "ok", submission.location, ctx)
    return Result(True, "ok", attendance=attendance)


# --- Check-out ---


def perform_check_out(employee, submission: Submission) -> Result:
    now = timezone.now()
    today = timezone.localdate(now)
    ctx: dict = {}
    try:
        check_employee(employee)
        attendance = Attendance.objects.filter(employee=employee, date=today, check_in_at__isnull=False).first()
        if attendance is None:
            raise Rejected("not_checked_in")
        # Kun boshidagi smena vaqtlari nusxasi ishlatiladi (smena keyin o'zgargan bo'lsa ham).
        closes = attendance.expected_end + timedelta(minutes=settings.CHECK_OUT_LATE_MINUTES)
        if now > closes:
            raise Rejected("outside_shift_window", opens=_hm(attendance.check_in_at), closes=_hm(closes))

        distance, score = _verify_submission(employee, submission, ctx)

        with transaction.atomic():
            attendance = Attendance.objects.select_for_update().get(pk=attendance.pk)
            old_photo = attendance.check_out_photo.name if attendance.check_out_photo else None
            early = now < attendance.expected_end
            # Takroriy check-out: oxirgisi yoziladi.
            attendance.check_out_at = now
            attendance.check_out_status = (
                Attendance.CheckOutStatus.EARLY_LEAVE if early else Attendance.CheckOutStatus.NORMAL
            )
            attendance.early_leave_minutes = _minutes(attendance.expected_end - now) if early else 0
            attendance.overtime_minutes = 0 if early else _minutes(now - attendance.expected_end)
            attendance.check_out_distance_m = distance
            attendance.check_out_score = score
            attendance.check_out_photo.save(_photo_name(), ContentFile(submission.photo), save=False)
            attendance.save()
            if old_photo:
                storage = attendance.check_out_photo.storage
                transaction.on_commit(lambda: storage.delete(old_photo))
    except Rejected as rejection:
        return _reject(employee, AttendanceAttempt.Kind.CHECK_OUT, rejection, submission, ctx)

    record_attempt(employee, AttendanceAttempt.Kind.CHECK_OUT, True, "ok", submission.location, ctx)
    return Result(True, "ok", attendance=attendance)


# --- Yordamchilar ---


def _reject(employee, kind, rejection: Rejected, submission: Submission, ctx: dict) -> Result:
    record_attempt(employee, kind, False, rejection.reason, submission.location, ctx, photo=submission.photo)
    return Result(False, rejection.reason, details=rejection.details)


def record_attempt(employee, kind, success: bool, reason: str, location: Location | None, ctx: dict, photo=None):
    attempt = AttendanceAttempt(
        employee=employee,
        kind=kind,
        success=success,
        reason=reason,
        lat=location.lat if location else None,
        lng=location.lng if location else None,
        accuracy=location.accuracy if location else None,
        distance_m=ctx.get("distance_m"),
        score=ctx.get("score"),
    )
    if photo:
        attempt.photo.save(_photo_name(), ContentFile(photo), save=False)
    attempt.save()
    return attempt


def _photo_name() -> str:
    return f"{uuid.uuid4().hex}.jpg"


def _minutes(delta: timedelta) -> int:
    return max(0, int(delta.total_seconds() // 60))


def _hm(moment: datetime) -> str:
    return timezone.localtime(moment).strftime("%H:%M")


def _round(value: float | None) -> int | None:
    return None if value is None else round(value)
