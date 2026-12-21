"""Validation of due dates and the new list filters."""

from datetime import date

import pytest
from pydantic import ValidationError

from bugtracker.schemas import IssueQuery, IssueUpdate


def test_a_due_date_is_parsed_and_may_be_cleared():
    assert IssueUpdate(due_date="2026-12-31").due_date == date(2026, 12, 31)
    assert IssueUpdate(due_date=None).model_dump(exclude_unset=True) == {"due_date": None}


@pytest.mark.parametrize("value", ["not a date", "1999-12-31", "2101-01-01", "2026-02-30", ""])
def test_bad_due_dates_are_rejected(value):
    with pytest.raises(ValidationError):
        IssueUpdate(due_date=value)


def test_other_fields_still_cannot_be_null():
    with pytest.raises(ValidationError):
        IssueUpdate(title=None)
    with pytest.raises(ValidationError):
        IssueUpdate(status=None, due_date="2026-12-31")


def test_the_list_accepts_due_date_filters_and_sorting():
    query = IssueQuery(
        overdue="true", unscheduled="false", due_from="2026-12-01", sort="-due_date"
    )
    assert query.overdue is True and query.unscheduled is False
    assert query.due_from == date(2026, 12, 1) and query.due_to is None
    with pytest.raises(ValidationError):
        IssueQuery(due_to="soon")
