"""Tests run against a real PostgreSQL + pgvector database, built by the migrations."""

import os

import pytest
from flask_migrate import upgrade
from sqlalchemy import text

from bugtracker import create_app
from bugtracker.extensions import db, limiter
from bugtracker.services import triage, users

DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://bugtracker:bugtracker@localhost:5432/bugtracker_test",
)
PASSWORD = "correct-horse-battery"


@pytest.fixture(scope="session")
def settings(tmp_path_factory):
    return {
        "APP_ENV": "testing",
        "SQLALCHEMY_DATABASE_URI": DATABASE_URL,
        "EMBEDDING_PROVIDER": "hashing",
        "CLASSIFIER_FEATURES": "tfidf",
        "TRIAGE_MODEL_PATH": str(tmp_path_factory.mktemp("models") / "triage.joblib"),
        "DUPLICATE_THRESHOLD": 0.35,
        "CATEGORY_THRESHOLD": 0.5,
        "AUTO_APPLY_SEVERITY": False,
        "WTF_CSRF_ENABLED": False,
        "RATELIMIT_ENABLED": True,  # switched off per test by the app fixture
        "METRICS_TOKEN": "",
        "ALLOW_REGISTRATION": True,
    }


@pytest.fixture(scope="session")
def application(settings):
    # Safety net: these tests wipe the database.
    assert DATABASE_URL.rsplit("/", 1)[-1].endswith("_test"), "use a database ending _test"
    app = create_app(settings)
    with app.app_context():
        db.session.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
        db.session.commit()
        upgrade()
        triage.retrain()
    return app


@pytest.fixture
def app(application):
    with application.app_context():
        db.session.execute(
            text(
                "TRUNCATE users, issues, comments, attachments, triage_predictions, "
                "duplicate_candidates, issue_embeddings RESTART IDENTITY CASCADE"
            )
        )
        db.session.commit()
    limiter.enabled = False
    yield application


@pytest.fixture
def ctx(app):
    with app.app_context():
        yield app


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def accounts(app):
    """One user of each role, plus a second reporter."""
    wanted = {
        "admin": "admin",
        "dev": "developer",
        "reporter": "reporter",
        "other": "reporter",
    }
    with app.app_context():
        return {
            name: users.create_user(name, f"{name}@example.com", PASSWORD, role).id
            for name, role in wanted.items()
        }


@pytest.fixture
def auth(client, accounts):
    """auth("dev") -> headers for that user."""
    cache = {}

    def headers(name: str) -> dict:
        if name not in cache:
            response = client.post(
                "/api/v1/auth/login", json={"username": name, "password": PASSWORD}
            )
            cache[name] = {"Authorization": f"Bearer {response.json['access_token']}"}
        return cache[name]

    return headers


@pytest.fixture
def make_issue(client, auth):
    def make(user="reporter", **fields):
        payload = {
            "title": "Search results are very slow",
            "description": "Searching for a common word takes ten seconds to respond.",
        } | fields
        response = client.post("/api/v1/issues", json=payload, headers=auth(user))
        assert response.status_code == 201, response.json
        return response.json

    return make
