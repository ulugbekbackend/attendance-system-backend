from datetime import date, time

import pytest

from attendance.geo import haversine_m
from attendance.shifts import get_shift_window

from .factories import EmployeeFactory


def test_haversine_zero_distance():
    assert haversine_m(41.31, 69.24, 41.31, 69.24) == 0


def test_haversine_known_distance():
    # Kenglik bo'yicha 0.001° ≈ 111 m.
    assert haversine_m(41.311, 69.24, 41.312, 69.24) == pytest.approx(111.2, abs=0.5)


def test_haversine_tashkent_samarkand():
    assert haversine_m(41.2995, 69.2401, 39.6542, 66.9597) == pytest.approx(268_000, rel=0.02)


@pytest.mark.django_db
def test_shift_window_weekday_saturday_sunday():
    employee = EmployeeFactory()  # Du-Ju 9-18, Sh 9-15

    monday = get_shift_window(employee, date(2026, 10, 12))
    saturday = get_shift_window(employee, date(2026, 10, 17))

    assert (monday.start.time(), monday.end.time()) == (time(9), time(18))
    assert str(monday.start.tzinfo) == "Asia/Tashkent"
    assert saturday.end.time() == time(15)
    assert get_shift_window(employee, date(2026, 10, 18)) is None
