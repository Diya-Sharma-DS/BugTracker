import csv
import io
from datetime import timedelta

from sqlalchemy import case, func, nulls_last, or_, select

from bugtracker.errors import Conflict, Invalid, NotFound
from bugtracker.extensions import db
from bugtracker.ml.taxonomy import CATEGORIES, SEVERITIES, STATUSES
from bugtracker.models import Attachment, Comment, Issue, TriagePrediction, User, utcnow
from bugtracker.schemas import IssueCreate, IssueQuery, IssueUpdate, clean
from bugtracker.security import permissions
from bugtracker.services import triage

TRANSITIONS = {
    "open": {"progress", "closed"},
    "progress": {"open", "closed"},
    "closed": {"open"},
}
ATTACHMENT_TYPES = {"png", "jpg", "jpeg", "gif", "webp", "log", "txt"}


def get_issue(issue_id: int) -> Issue:
    issue = db.session.get(Issue, issue_id) if 0 < issue_id < 2**31 else None
    if issue is None:
        raise NotFound("Issue not found")
    return issue


def create_issue(user: User, data: IssueCreate) -> Issue:
    issue = Issue(**data.model_dump(), reporter_id=user.id, status="open")
    db.session.add(issue)
    db.session.flush()  # assigns the id
    triage.analyse(issue)
    db.session.commit()
    return issue


def check_transition(current: str, new: str) -> None:
    if new != current and new not in TRANSITIONS[current]:
        raise Conflict(f"An issue cannot go from {current} to {new}")


def update_issue(user: User, issue: Issue, data: IssueUpdate) -> Issue:
    changes = data.model_dump(exclude_unset=True)
    changes = {k: v for k, v in changes.items() if getattr(issue, k) != v}
    content = {"title", "description"}

    if content & changes.keys():
        permissions.require(permissions.can_edit_content(user, issue))
    if changes.keys() - content:
        permissions.require(permissions.can_manage_workflow(user))

    if "status" in changes:
        check_transition(issue.status, changes["status"])
        issue.closed_at = utcnow() if changes["status"] == "closed" else None
        if changes["status"] == "open":
            issue.duplicate_of_id = None
    if changes.get("assignee_id") is not None:
        assignee = db.session.get(User, changes["assignee_id"])
        if assignee is None or not assignee.is_active or not permissions.is_staff(assignee):
            raise Invalid("Issues can only be assigned to an active developer or admin")

    for name, value in changes.items():
        setattr(issue, name, value)

    # Setting a label by hand counts as reviewing the model's suggestion.
    prediction = issue.prediction
    if prediction and {"category", "severity"} & changes.keys():
        matches = (issue.category, issue.severity) == (
            prediction.category,
            prediction.severity,
        )
        prediction.review_status = "accepted" if matches else "overridden"
        triage.close_review(user, prediction)

    db.session.flush()
    if content & changes.keys():
        triage.analyse(issue)
    db.session.commit()
    db.session.refresh(issue)
    return issue


def delete_issue(user: User, issue: Issue) -> None:
    permissions.require(permissions.can_delete_issue(user))
    db.session.delete(issue)
    db.session.commit()


def _filtered(query: IssueQuery):
    statement = select(Issue)
    for name in ("status", "category", "severity", "assignee_id", "reporter_id"):
        value = getattr(query, name)
        if value is not None:
            statement = statement.where(getattr(Issue, name) == value)
    if query.unassigned:
        statement = statement.where(Issue.assignee_id.is_(None))
    if query.needs_review is not None:
        pending = Issue.prediction.has(TriagePrediction.needs_review)
        statement = statement.where(pending if query.needs_review else ~pending)
    if query.overdue:
        statement = statement.where(Issue.due_date < utcnow().date(), Issue.status != "closed")
    if query.unscheduled:
        statement = statement.where(Issue.due_date.is_(None))
    if query.due_from:
        statement = statement.where(Issue.due_date >= query.due_from)
    if query.due_to:
        statement = statement.where(Issue.due_date <= query.due_to)
    if query.q:
        statement = statement.where(
            or_(
                Issue.title.icontains(query.q, autoescape=True),
                Issue.description.icontains(query.q, autoescape=True),
            )
        )
    return statement


def list_issues(query: IssueQuery):
    statement = _filtered(query)
    name = query.sort.lstrip("-")
    if name == "severity":  # by rank, not alphabetically; unset sorts lowest
        column = case(
            {s: i for i, s in enumerate(SEVERITIES, 1)}, value=Issue.severity, else_=0
        )
    elif name == "status":
        column = case({s: i for i, s in enumerate(STATUSES)}, value=Issue.status)
    else:
        column = getattr(Issue, name)
    descending = query.sort.startswith("-")
    ordering = column.desc() if descending else column.asc()
    if name == "due_date":  # bugs without a due date always come last
        ordering = nulls_last(ordering)
    statement = statement.order_by(
        ordering,
        Issue.id.desc() if descending else Issue.id.asc(),  # stable pages
    )
    return db.paginate(statement, page=query.page, per_page=query.per_page, error_out=False)


def stats() -> dict:
    def grouped(column, keys):
        counts = dict(db.session.execute(select(column, func.count()).group_by(column)).all())
        return {key: counts.get(key, 0) for key in keys}

    by_status = grouped(Issue.status, STATUSES)
    return {
        "total": sum(by_status.values()),
        "by_status": by_status,
        "by_category": grouped(Issue.category, CATEGORIES),
        "by_severity": grouped(Issue.severity, SEVERITIES),
        "needs_review": db.session.scalar(
            select(func.count()).where(TriagePrediction.needs_review)
        ),
        "overdue": db.session.scalar(
            select(func.count()).where(
                Issue.due_date < utcnow().date(), Issue.status != "closed"
            )
        ),
    }


def due_soon(days: int = 7, limit: int = 6) -> list[Issue]:
    """Bugs that are overdue or due within `days`, soonest first. Closed bugs are left out."""
    cutoff = utcnow().date() + timedelta(days=days)
    statement = (
        select(Issue)
        .where(Issue.due_date <= cutoff, Issue.status != "closed")
        .order_by(Issue.due_date.asc(), Issue.id.asc())
        .limit(limit)
    )
    return list(db.session.scalars(statement).unique())


def csv_safe(value) -> str:
    """Stop spreadsheet programs from executing a cell as a formula."""
    value = "" if value is None else str(value)
    return f"'{value}" if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value


def export_csv() -> str:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        ["ID", "Title", "Category", "Severity", "Status", "Assigned To", "Date", "Due Date"]
    )
    for issue in db.session.scalars(select(Issue).order_by(Issue.id)).unique():
        writer.writerow(
            csv_safe(v)
            for v in (
                issue.id,
                issue.title,
                issue.category,
                issue.severity,
                issue.status,
                issue.assignee.username if issue.assignee else "Unassigned",
                issue.created_at.strftime("%Y-%m-%d %H:%M"),
                issue.due_date.isoformat() if issue.due_date else "",
            )
        )
    return output.getvalue()


def add_comment(user: User, issue: Issue, body: str) -> Comment:
    comment = Comment(issue_id=issue.id, author=user, body=body)
    db.session.add(comment)
    db.session.commit()
    return comment


def delete_comment(user: User, comment_id: int) -> int:
    comment = db.session.get(Comment, comment_id) if 0 < comment_id < 2**31 else None
    if comment is None:
        raise NotFound("Comment not found")
    permissions.require(permissions.can_delete_comment(user, comment))
    issue_id = comment.issue_id
    db.session.delete(comment)
    db.session.commit()
    return issue_id


def add_attachment(
    user: User, issue: Issue, filename: str, data: bytes, max_bytes: int
) -> Attachment:
    permissions.require(permissions.can_attach(user, issue))
    # Keep only the final path component and printable characters.
    name = clean((filename or "").replace("\\", "/").rsplit("/", 1)[-1])
    name = " ".join(name.split())[-200:]
    if "." not in name or name.rsplit(".", 1)[1].lower() not in ATTACHMENT_TYPES:
        raise Invalid(f"Allowed file types: {', '.join(sorted(ATTACHMENT_TYPES))}")
    if not data or len(data) > max_bytes:
        raise Invalid(f"The file must be between 1 byte and {max_bytes} bytes")
    if len(issue.attachments) >= 5:
        raise Conflict("An issue can have at most 5 attachments")
    attachment = Attachment(
        issue_id=issue.id, uploaded_by_id=user.id, filename=name, size=len(data), data=data
    )
    db.session.add(attachment)
    db.session.commit()
    return attachment


def get_attachment(attachment_id: int) -> Attachment:
    found = db.session.get(Attachment, attachment_id) if 0 < attachment_id < 2**31 else None
    if found is None:
        raise NotFound("Attachment not found")
    return found
