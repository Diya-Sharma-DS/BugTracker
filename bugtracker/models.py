"""The relational data model (PostgreSQL + pgvector)."""

from datetime import UTC, date, datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from bugtracker.extensions import db
from bugtracker.ml.embeddings import EMBEDDING_DIM
from bugtracker.ml.taxonomy import CATEGORIES, SEVERITIES, STATUSES

ROLES = ("reporter", "developer", "admin")
REVIEW_STATUSES = ("pending", "accepted", "overridden")
DUPLICATE_STATUSES = ("suggested", "confirmed", "rejected")


def utcnow() -> datetime:
    return datetime.now(UTC)


def one_of(column: str, values: tuple[str, ...]) -> CheckConstraint:
    options = ", ".join(f"'{value}'" for value in values)
    return CheckConstraint(f"{column} IN ({options})", name=f"{column}_valid")


def created_column() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), default=utcnow, server_default=func.now())


class User(db.Model):
    __tablename__ = "users"
    __table_args__ = (one_of("role", ROLES),)

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(30), unique=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    role: Mapped[str] = mapped_column(String(20), default="reporter")
    is_active: Mapped[bool] = mapped_column(default=True)
    token_version: Mapped[int] = mapped_column(default=0)  # bump to revoke all logins
    created_at: Mapped[datetime] = created_column()


class Issue(db.Model):
    __tablename__ = "issues"
    __table_args__ = (
        one_of("category", CATEGORIES),
        one_of("severity", SEVERITIES),
        one_of("status", STATUSES),
        CheckConstraint("duplicate_of_id <> id", name="not_own_duplicate"),
        Index("ix_issues_status_severity", "status", "severity"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(String(20), index=True)
    severity: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="open")
    reporter_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    assignee_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    duplicate_of_id: Mapped[int | None] = mapped_column(
        ForeignKey("issues.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now(), index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, server_default=func.now()
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    due_date: Mapped[date | None] = mapped_column(Date, index=True)

    reporter: Mapped[User] = relationship(foreign_keys=[reporter_id], lazy="joined")
    assignee: Mapped[User | None] = relationship(foreign_keys=[assignee_id], lazy="joined")
    comments: Mapped[list["Comment"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="Comment.id"
    )
    attachments: Mapped[list["Attachment"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="Attachment.id"
    )
    prediction: Mapped["TriagePrediction | None"] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, uselist=False
    )
    duplicate_candidates: Mapped[list["DuplicateCandidate"]] = relationship(
        foreign_keys="DuplicateCandidate.issue_id",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="DuplicateCandidate.score.desc()",
    )

    @property
    def due_state(self) -> str | None:
        """None (no due date), "done" (closed), "overdue", "today" or "upcoming".

        Days are counted in UTC, like every other timestamp in the app.
        """
        if self.due_date is None:
            return None
        if self.status == "closed":
            return "done"
        today = utcnow().date()
        if self.due_date < today:
            return "overdue"
        return "today" if self.due_date == today else "upcoming"

    @property
    def is_overdue(self) -> bool:
        return self.due_state == "overdue"


class Comment(db.Model):
    __tablename__ = "comments"

    id: Mapped[int] = mapped_column(primary_key=True)
    issue_id: Mapped[int] = mapped_column(
        ForeignKey("issues.id", ondelete="CASCADE"), index=True
    )
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_column()

    author: Mapped[User] = relationship(lazy="joined")


class Attachment(db.Model):
    __tablename__ = "attachments"

    id: Mapped[int] = mapped_column(primary_key=True)
    issue_id: Mapped[int] = mapped_column(
        ForeignKey("issues.id", ondelete="CASCADE"), index=True
    )
    uploaded_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    filename: Mapped[str] = mapped_column(String(200))
    size: Mapped[int]
    data: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    created_at: Mapped[datetime] = created_column()


class TriagePrediction(db.Model):
    __tablename__ = "triage_predictions"
    __table_args__ = (one_of("review_status", REVIEW_STATUSES),)

    issue_id: Mapped[int] = mapped_column(
        ForeignKey("issues.id", ondelete="CASCADE"), primary_key=True
    )
    category: Mapped[str] = mapped_column(String(20))
    category_confidence: Mapped[float]
    severity: Mapped[str] = mapped_column(String(20))
    severity_confidence: Mapped[float]
    model_version: Mapped[str] = mapped_column(String(80))
    needs_review: Mapped[bool] = mapped_column(default=True)
    review_reasons: Mapped[list] = mapped_column(JSON, default=list)
    auto_applied: Mapped[list] = mapped_column(JSON, default=list)
    review_status: Mapped[str] = mapped_column(String(20), default="pending")
    reviewed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_column()

    reviewed_by: Mapped[User | None] = relationship()


class DuplicateCandidate(db.Model):
    __tablename__ = "duplicate_candidates"
    __table_args__ = (one_of("status", DUPLICATE_STATUSES),)

    issue_id: Mapped[int] = mapped_column(
        ForeignKey("issues.id", ondelete="CASCADE"), primary_key=True
    )
    candidate_id: Mapped[int] = mapped_column(
        ForeignKey("issues.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    score: Mapped[float]
    status: Mapped[str] = mapped_column(String(20), default="suggested")

    candidate: Mapped[Issue] = relationship(foreign_keys=[candidate_id])


class IssueEmbedding(db.Model):
    __tablename__ = "issue_embeddings"
    __table_args__ = (
        Index(
            "ix_issue_embeddings_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    issue_id: Mapped[int] = mapped_column(
        ForeignKey("issues.id", ondelete="CASCADE"), primary_key=True
    )
    provider: Mapped[str] = mapped_column(String(20))
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM))
