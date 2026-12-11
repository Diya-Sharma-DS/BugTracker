import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from bugtracker.extensions import db
from bugtracker.models import Comment, Issue, IssueEmbedding, User


def new_user(name="u"):
    user = User(username=name, email=f"{name}@example.com", password_hash="x")
    db.session.add(user)
    db.session.flush()
    return user


def new_issue(user, **fields):
    issue = Issue(title="Title", description="Description", reporter_id=user.id, **fields)
    db.session.add(issue)
    db.session.flush()
    return issue


def test_migrations_match_the_models(ctx):
    with db.engine.connect() as connection:
        differences = compare_metadata(MigrationContext.configure(connection), db.metadata)
    assert differences == []


@pytest.mark.parametrize(
    "fields", [{"status": "done"}, {"severity": "urgent"}, {"category": "Hardware"}]
)
def test_check_constraints(ctx, fields):
    with pytest.raises(IntegrityError):
        new_issue(new_user(), **fields)
    db.session.rollback()


def test_usernames_are_unique(ctx):
    new_user("same")
    with pytest.raises(IntegrityError):
        new_user("same")
    db.session.rollback()


def test_deleting_an_issue_cascades(ctx):
    user = new_user()
    issue = new_issue(user)
    db.session.add(Comment(issue_id=issue.id, author_id=user.id, body="hello"))
    db.session.add(IssueEmbedding(issue_id=issue.id, provider="hashing", embedding=[0.1] * 384))
    db.session.commit()
    db.session.execute(text("DELETE FROM issues"))
    db.session.commit()
    for model in (Comment, IssueEmbedding):
        assert db.session.scalar(select(func.count()).select_from(model)) == 0


def test_pgvector_orders_by_cosine_distance(ctx):
    user = new_user()
    vectors = {"near": [1.0, 0.1] + [0.0] * 382, "far": [0.0, 1.0] + [0.0] * 382}
    ids = {}
    for name, vector in vectors.items():
        ids[name] = new_issue(user).id
        db.session.add(IssueEmbedding(issue_id=ids[name], provider="hashing", embedding=vector))
    db.session.commit()
    query = [1.0] + [0.0] * 383
    order = db.session.scalars(
        select(IssueEmbedding.issue_id).order_by(
            IssueEmbedding.embedding.cosine_distance(query)
        )
    ).all()
    assert order == [ids["near"], ids["far"]]
