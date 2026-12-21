"""Month-grid helpers for the calendar view. Pure functions: no database, no Flask."""

import calendar
import re
from datetime import date

FIRST_MONTH = date(2000, 1, 1)  # the same range that due dates are limited to
LAST_MONTH = date(2100, 12, 1)


def parse_month(value: str | None, today: date) -> date:
    """The first day of the month in `value` ("2026-12"); this month if it is missing or bad."""
    fallback = today.replace(day=1)
    if not re.fullmatch(r"\d{4}-\d{2}", value or ""):
        return fallback
    try:
        first = date(int(value[:4]), int(value[5:]), 1)
    except ValueError:
        return fallback
    return first if FIRST_MONTH <= first <= LAST_MONTH else fallback


def month_grid(first: date) -> list[list[date]]:
    """Whole weeks (Monday first) that cover the month, with the days either side filled in."""
    return calendar.Calendar(firstweekday=0).monthdatescalendar(first.year, first.month)


def shift_month(first: date, delta: int) -> date:
    index = first.year * 12 + (first.month - 1) + delta
    return date(index // 12, index % 12 + 1, 1)


def neighbours(first: date) -> tuple[date | None, date | None]:
    """The previous and next month, or None where the range of supported dates ends."""
    earlier = shift_month(first, -1) if first > FIRST_MONTH else None
    later = shift_month(first, 1) if first < LAST_MONTH else None
    return earlier, later
