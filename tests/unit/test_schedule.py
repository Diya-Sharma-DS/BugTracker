"""The calendar's month arithmetic, which needs no database."""

from datetime import date

import pytest

from bugtracker.services import schedule

TODAY = date(2026, 12, 20)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2030-01", date(2030, 1, 1)),
        ("2026-12", date(2026, 12, 1)),
        (None, date(2026, 12, 1)),
        ("", date(2026, 12, 1)),
        ("garbage", date(2026, 12, 1)),
        ("2030-13", date(2026, 12, 1)),
        ("2030-00", date(2026, 12, 1)),
        ("2030-01-05", date(2026, 12, 1)),
        ("1999-12", date(2026, 12, 1)),  # before the supported range
        ("2101-01", date(2026, 12, 1)),  # after it
    ],
)
def test_parse_month(value, expected):
    assert schedule.parse_month(value, TODAY) == expected


def test_a_month_is_whole_weeks_starting_on_monday():
    weeks = schedule.month_grid(date(2026, 12, 1))  # 1 December 2026 is a Tuesday
    assert len(weeks) == 5
    assert all(len(week) == 7 and week[0].weekday() == 0 for week in weeks)
    assert weeks[0][0] == date(2026, 11, 30) and weeks[-1][-1] == date(2027, 1, 3)


def test_a_month_that_fits_exactly_has_four_weeks():
    weeks = schedule.month_grid(date(2027, 2, 1))  # a Monday, in a 28-day month
    assert len(weeks) == 4
    assert weeks[0][0] == date(2027, 2, 1) and weeks[-1][-1] == date(2027, 2, 28)


def test_neighbouring_months_stop_at_the_supported_range():
    assert schedule.neighbours(date(2026, 1, 1)) == (date(2025, 12, 1), date(2026, 2, 1))
    assert schedule.neighbours(date(2000, 1, 1)) == (None, date(2000, 2, 1))
    assert schedule.neighbours(date(2100, 12, 1)) == (date(2100, 11, 1), None)
