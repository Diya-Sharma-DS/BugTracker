"""Management commands: flask --app bugtracker <command>."""

import click
from flask import Flask
from sqlalchemy import select

from bugtracker.errors import AppError
from bugtracker.extensions import db
from bugtracker.models import Issue, IssueEmbedding, User
from bugtracker.schemas import IssueCreate, RegisterIn
from bugtracker.services import issues, triage, users

DEMO_ISSUES = [
    (
        "Login page is blank in Firefox",
        "The sign-in screen renders white and nobody can log in.",
    ),
    (
        "Firefox shows empty login screen",
        "Opening the sign in page in Firefox displays nothing.",
    ),
    ("Search takes ten seconds", "Searching for a common word is extremely slow to respond."),
    ("SQL injection in search box", "A quote in the search term returns every database row."),
    (
        "GET /orders/{id} returns 500",
        "An unknown order id gives a server error instead of 404.",
    ),
]


def register_cli(app: Flask) -> None:
    @app.cli.command("create-user")
    @click.argument("username")
    @click.argument("email")
    @click.option(
        "--role", type=click.Choice(["reporter", "developer", "admin"]), default="admin"
    )
    @click.password_option(envvar="BUGTRACKER_PASSWORD")
    def create_user(username, email, role, password):
        """Create a user (the way to make the first admin)."""
        try:
            data = RegisterIn(username=username, email=email, password=password)
            users.create_user(data.username, data.email, data.password, role)
        except (AppError, ValueError) as error:
            raise click.ClickException(str(error)) from None
        click.echo(f"Created {role} {username}")

    @app.cli.command("seed-demo")
    @click.password_option(envvar="DEMO_PASSWORD", help="Password for the three demo users.")
    def seed_demo(password):
        """Create demo users (admin, dev, reporter) and sample issues. Not for production."""
        if app.config["APP_ENV"] == "production":
            raise click.ClickException("Refusing to seed demo accounts in production")
        if len(password) < 10:
            raise click.ClickException("The password needs at least 10 characters")
        if db.session.scalar(select(User.id).where(User.username == "admin")):
            raise click.ClickException("Demo data already exists")
        for name, role in (("admin", "admin"), ("dev", "developer"), ("reporter", "reporter")):
            users.create_user(name, f"{name}@example.com", password, role)
        reporter = db.session.scalar(select(User).where(User.username == "reporter"))
        for title, description in DEMO_ISSUES:
            issues.create_issue(reporter, IssueCreate(title=title, description=description))
        click.echo("Created users admin, dev, reporter and 5 sample issues")

    @app.cli.command("train")
    def train():
        """Train the classifier from the seed set plus human-reviewed issues."""
        click.echo(triage.retrain())

    @app.cli.command("reindex")
    def reindex():
        """Re-embed every issue (needed after changing EMBEDDING_PROVIDER)."""
        embedder = triage.engine().embedder
        count = 0
        for issue in db.session.scalars(select(Issue).order_by(Issue.id)).unique():
            vector = embedder.encode([f"{issue.title}\n{issue.description}"])[0]
            db.session.merge(
                IssueEmbedding(issue_id=issue.id, provider=embedder.name, embedding=vector)
            )
            count += 1
        db.session.commit()
        click.echo(f"Re-embedded {count} issues with {embedder.name}")
