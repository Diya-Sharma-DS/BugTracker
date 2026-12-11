"""Authorisation rules as pure functions, so they are easy to read and to test."""

from bugtracker.errors import Forbidden

STAFF = frozenset({"developer", "admin"})


def is_staff(user) -> bool:
    return user.role in STAFF


def can_edit_content(user, issue) -> bool:
    """Reporters may correct their own report while it is still open."""
    return is_staff(user) or (issue.reporter_id == user.id and issue.status == "open")


def can_manage_workflow(user) -> bool:
    """Category, severity, status, assignee, triage review and export."""
    return is_staff(user)


def can_delete_issue(user) -> bool:
    return user.role == "admin"


def can_delete_comment(user, comment) -> bool:
    return user.role == "admin" or comment.author_id == user.id


def can_attach(user, issue) -> bool:
    return is_staff(user) or issue.reporter_id == user.id


def require(allowed: bool, message: str = "You do not have permission to do this") -> None:
    if not allowed:
        raise Forbidden(message)
