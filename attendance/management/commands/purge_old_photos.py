from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from attendance.models import Attendance, AttendanceAttempt


class Command(BaseCommand):
    help = "ATTENDANCE_PHOTO_RETENTION_DAYS dan eski check-in/out va urinish rasmlarini diskdan o'chiradi."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Faqat sanaydi, o'chirmaydi.")

    def handle(self, *args, dry_run=False, **options):
        days = settings.ATTENDANCE_PHOTO_RETENTION_DAYS
        cutoff = timezone.now() - timedelta(days=days)
        removed = 0

        for attendance in Attendance.objects.filter(date__lt=timezone.localdate(cutoff)).exclude(
            check_in_photo="", check_out_photo=""
        ):
            for field in ("check_in_photo", "check_out_photo"):
                removed += self._clear(attendance, field, dry_run)

        for attempt in AttendanceAttempt.objects.filter(created_at__lt=cutoff).exclude(photo=""):
            removed += self._clear(attempt, "photo", dry_run)

        verb = "o'chiriladi" if dry_run else "o'chirildi"
        self.stdout.write(self.style.SUCCESS(f"{days} kundan eski {removed} ta rasm {verb}."))

    def _clear(self, obj, field: str, dry_run: bool) -> int:
        file = getattr(obj, field)
        if not file:
            return 0
        if not dry_run:
            file.delete(save=False)
            setattr(obj, field, "")
            obj.save(update_fields=[field])
        return 1
