from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from bugtracker.errors import Conflict, Forbidden
from bugtracker.schemas import (
    IssueCreate,
    IssueQuery,
    IssueUpdate,
    RegisterIn,
    ReviewIn,
)
from bugtracker.security import permissions
from bugtracker.services.issues import check_transition, csv_safe

ADMIN, DEV = NS(id=1, role="admin"), NS(id=2, role="developer")
OWNER, STRANGER = NS(id=3, role="reporter"), NS(id=4, role="reporter")


@pytest.mark.parametrize(
    "user,status,allowed",
    [
        (ADMIN, "closed", True),
        (DEV, "closed", True),
        (OWNER, "open", True),
        (OWNER, "progress", False),
        (STRANGER, "open", False),
    ],
)
def test_who_may_edit_an_issue(user, status, allowed):
    assert permissions.can_edit_content(user, NS(reporter_id=3, status=status)) is allowed


def test_delete_rules():
    assert permissions.can_delete_issue(ADMIN)
    assert not permissions.can_delete_issue(DEV)
    assert permissions.can_delete_comment(OWNER, NS(author_id=3))
    assert not permissions.can_delete_comment(DEV, NS(author_id=3))
    with pytest.raises(Forbidden):
        permissions.require(False)


@pytest.mark.parametrize("current,new", [("open", "closed"), ("progress", "open")])
def test_allowed_transitions(current, new):
    check_transition(current, new)


def test_closed_issue_must_be_reopened_first():
    with pytest.raises(Conflict):
        check_transition("closed", "progress")


@pytest.mark.parametrize("value", ["=1+1", "+cmd", "-2", "@x"])
def test_csv_formulas_are_neutralised(value):
    assert csv_safe(value) == f"'{value}"


def test_input_is_sanitised():
    issue = IssueCreate(
        title="  A\x00 bad\n title\u202e ", description="line one\r\nline two\x07"
    )
    assert issue.title == "A bad title"
    assert issue.description == "line one\nline two"


@pytest.mark.parametrize(
    "fields",
    [
        {"title": "ab"},
        {"title": "   "},
        {"title": "x" * 201},
        {"description": "short"},
        {"description": "x" * 10_001},
        {"severity": "urgent"},
        {"reporter_id": 1},
    ],
)
def test_invalid_issues_are_rejected(fields):
    base = {"title": "Valid title", "description": "A valid description."}
    with pytest.raises(ValidationError):
        IssueCreate(**(base | fields))


@pytest.mark.parametrize(
    "schema,fields",
    [
        (IssueUpdate, {}),
        (IssueUpdate, {"status": None}),
        (ReviewIn, {"action": "override"}),
        (ReviewIn, {"action": "accept", "severity": "low"}),
        (IssueQuery, {"per_page": 101}),
        (IssueQuery, {"page": 0}),
        (IssueQuery, {"sort": "password_hash"}),
        (RegisterIn, {"username": "a b", "email": "a@example.com", "password": "x" * 10}),
        (RegisterIn, {"username": "abc", "email": "nope", "password": "x" * 10}),
        (RegisterIn, {"username": "abc", "email": "a@example.com", "password": "short"}),
    ],
)
def test_invalid_requests_are_rejected(schema, fields):
    with pytest.raises(ValidationError):
        schema(**fields)


def test_assignee_may_be_cleared():
    assert IssueUpdate(assignee_id=None).model_dump(exclude_unset=True) == {"assignee_id": None}
