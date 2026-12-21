"""Input validation and sanitisation (pydantic).

Text is stored as written, minus control characters; it is escaped on output
(Jinja autoescaping, JSON encoding, CSV formula neutralisation).
"""

import re
from datetime import date
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    model_validator,
)

from bugtracker.ml.taxonomy import CATEGORIES, SEVERITIES, STATUSES

_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]")


def clean(value):
    """Normalise newlines and drop control and text-direction override characters."""
    if not isinstance(value, str):
        return value
    return _CONTROL.sub("", value.replace("\r\n", "\n")).strip()


def one_line(value: str) -> str:
    return " ".join(value.split())


def text(min_length: int, max_length: int):
    return Annotated[
        str,
        BeforeValidator(clean),
        StringConstraints(min_length=min_length, max_length=max_length),
    ]


Title = Annotated[text(3, 200), AfterValidator(one_line)]
Description = text(10, 10_000)
Category = Literal[CATEGORIES]
Severity = Literal[SEVERITIES]
Status = Literal[STATUSES]
DueDate = Annotated[date, Field(ge=date(2000, 1, 1), le=date(2100, 12, 31))]
Password = Annotated[str, StringConstraints(min_length=10, max_length=128)]


class Schema(BaseModel):
    # Unknown fields are rejected, which also blocks mass assignment (e.g. "role").
    model_config = ConfigDict(extra="forbid")


class RegisterIn(Schema):
    username: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.-]{3,30}$")]
    email: EmailStr
    password: Password


class LoginIn(Schema):
    username: Annotated[str, StringConstraints(max_length=254)]
    password: Annotated[str, StringConstraints(max_length=128)]


class RefreshIn(Schema):
    refresh_token: Annotated[str, StringConstraints(max_length=2000)]


class UserUpdate(Schema):
    role: Literal["reporter", "developer", "admin"] | None = None
    is_active: bool | None = None


class IssueCreate(Schema):
    title: Title
    description: Description
    category: Category | None = None
    severity: Severity | None = None


class TriagePreviewIn(Schema):
    title: Title
    description: Description


class IssueUpdate(Schema):
    title: Title | None = None
    description: Description | None = None
    category: Category | None = None
    severity: Severity | None = None
    status: Status | None = None
    assignee_id: int | None = Field(default=None, ge=1, le=2**31 - 1)
    due_date: DueDate | None = None

    @model_validator(mode="after")
    def something_to_do(self):
        if not self.model_fields_set:
            raise ValueError("provide at least one field to change")
        # Only the assignee and the due date may be explicitly cleared.
        clearable = {"assignee_id", "due_date"}
        nulls = [f for f in self.model_fields_set - clearable if getattr(self, f) is None]
        if nulls:
            raise ValueError(f"cannot be null: {', '.join(sorted(nulls))}")
        return self


class CommentIn(Schema):
    body: text(1, 5000)


class ReviewIn(Schema):
    action: Literal["accept", "override"]
    category: Category | None = None
    severity: Severity | None = None

    @model_validator(mode="after")
    def consistent(self):
        given = self.category is not None or self.severity is not None
        if self.action == "override" and not given:
            raise ValueError("override needs a category and/or a severity")
        if self.action == "accept" and given:
            raise ValueError("accept does not take a category or severity")
        return self


class DuplicateReviewIn(Schema):
    status: Literal["confirmed", "rejected"]


class IssueQuery(Schema):
    page: int = Field(1, ge=1, le=100_000)
    per_page: int = Field(20, ge=1, le=100)
    sort: Literal[
        "created_at",
        "-created_at",
        "updated_at",
        "-updated_at",
        "severity",
        "-severity",
        "status",
        "-status",
        "title",
        "-title",
        "due_date",
        "-due_date",
    ] = "-created_at"
    status: Status | None = None
    category: Category | None = None
    severity: Severity | None = None
    assignee_id: int | None = Field(None, ge=1, le=2**31 - 1)
    reporter_id: int | None = Field(None, ge=1, le=2**31 - 1)
    unassigned: bool = False
    needs_review: bool | None = None
    overdue: bool = False
    unscheduled: bool = False
    due_from: date | None = None
    due_to: date | None = None
    q: Annotated[str, BeforeValidator(clean), StringConstraints(max_length=200)] | None = None
