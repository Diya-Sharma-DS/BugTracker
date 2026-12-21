import io
import json
import logging

import pytest

from bugtracker import create_app
from tests.conftest import PASSWORD


def login(client, name):
    response = client.post("/login", data={"username": name, "password": PASSWORD})
    assert response.status_code == 302


def report(client, **extra):
    data = {
        "title": "<script>alert(1)</script>",
        "description": "The page shows a script tag as text.",
    }
    return client.post("/report", data=data | extra, content_type="multipart/form-data")


def test_pages_require_login(client):
    for path in ("/dashboard", "/bugs", "/report", "/bug/1", "/users", "/export/csv"):
        assert client.get(path).headers["Location"] == "/login"


def test_report_view_comment_and_escaping(client, accounts):
    login(client, "reporter")
    created = report(client, attachment=(io.BytesIO(b"trace"), "a.log"))
    assert created.headers["Location"] == "/bug/1"
    client.post("/bug/1/comment", data={"comment": "<b>bold</b>"})
    page = client.get("/bug/1")
    assert "&lt;script&gt;" in page.text and "<script>alert" not in page.text
    assert "&lt;b&gt;bold" in page.text
    assert "a.log" in page.text
    assert "Delete Bug" not in page.text and "Update Status" not in page.text
    for path in ("/dashboard", "/bugs", "/bugs?search=script&assigned=none&sort=-severity"):
        assert client.get(path).status_code == 200
    assert client.get("/attachment/1").data == b"trace"


def test_staff_workflow_in_the_browser(client, accounts):
    login(client, "admin")
    report(client)
    report(client)
    assert "Possible duplicates" in client.get("/bug/2").text
    posts = [
        ("/bug/2/assign", {"assigned_to": str(accounts["dev"])}),
        ("/bug/2/status", {"status": "progress"}),
        ("/bug/2/triage", {"action": "override", "severity": "low", "category": ""}),
        ("/bug/2/duplicate/1", {"status": "confirmed"}),
        ("/bug/2/comment", {"comment": "done"}),
        ("/comment/1/delete", {}),
        (f"/users/{accounts['other']}", {"role": "developer"}),
        ("/bug/2/delete", {}),
    ]
    for path, data in posts:
        assert client.post(path, data=data).status_code == 302, path
    assert client.get("/users").status_code == 200
    assert client.get("/export/csv").mimetype == "text/csv"
    assert client.get("/bug/2").status_code == 404


def test_form_errors_keep_the_input(client, accounts):
    login(client, "reporter")
    response = client.post("/report", data={"title": "ab", "description": "x" * 20})
    assert response.status_code == 422
    assert "x" * 20 in response.text


def test_browser_forbidden_and_logout(client, accounts):
    login(client, "reporter")
    report(client)
    assert client.post("/bug/1/delete").status_code == 403
    assert client.get("/users").status_code == 403
    client.post("/logout")
    assert client.get("/dashboard").headers["Location"] == "/login"


def test_csrf_is_enforced_on_forms_but_not_the_token_api(app, client, accounts, monkeypatch):
    monkeypatch.setitem(app.config, "WTF_CSRF_ENABLED", True)
    response = client.post("/login", data={"username": "dev", "password": PASSWORD})
    assert response.status_code == 400
    api = client.post("/api/v1/auth/login", json={"username": "dev", "password": PASSWORD})
    assert api.status_code == 200


def test_health_and_metrics(app, client, monkeypatch):
    assert client.get("/health/live").json == {"status": "ok"}
    ready = client.get("/health/ready").json
    assert ready["database"] == {"status": "ok", "revision": "0002"}
    assert ready["triage"]["status"] == "ok"
    assert "http_requests_total" in client.get("/metrics").text
    monkeypatch.setitem(app.config, "METRICS_TOKEN", "scrape-token")
    assert client.get("/metrics").status_code == 401
    headers = {"Authorization": "Bearer scrape-token"}
    assert client.get("/metrics", headers=headers).status_code == 200


def test_missing_model_degrades_gracefully(app, client, auth, make_issue, monkeypatch):
    monkeypatch.setitem(app.config, "TRIAGE_MODEL_PATH", "/nonexistent/model")
    assert client.get("/health/ready").json["triage"]["status"] == "unavailable"
    assert make_issue()["triage"]["prediction"] is None
    draft = {"title": "Some title", "description": "Some description text"}
    response = client.post("/api/v1/triage/preview", json=draft, headers=auth("dev"))
    assert response.status_code == 409


@pytest.mark.parametrize(
    "kwargs,status",
    [
        ({"data": "not json"}, 415),
        ({"data": "{broken", "content_type": "application/json"}, 400),
        ({"json": [1, 2]}, 400),
        ({"json": {}}, 422),
    ],
)
def test_error_shape(client, auth, kwargs, status):
    response = client.post("/api/v1/issues", headers=auth("dev"), **kwargs)
    assert response.status_code == status
    assert set(response.json["error"]) >= {"code", "message", "request_id"}


def test_unknown_routes_and_methods(client):
    assert client.get("/api/v1/nope").json["error"]["code"] == "not_found"
    response = client.put("/api/v1/issues")
    assert response.status_code == 405
    assert "GET" in response.headers["Allow"]


def test_unexpected_errors_do_not_leak(client, auth, monkeypatch):
    def explode():
        raise RuntimeError("secret internals")

    monkeypatch.setattr("bugtracker.services.issues.stats", explode)
    response = client.get("/api/v1/stats", headers=auth("dev"))
    assert response.status_code == 500
    assert "secret internals" not in response.text


def test_request_logs_are_structured_and_hold_no_query(client, caplog):
    caplog.set_level(logging.INFO, logger="bugtracker")
    response = client.get("/login?token=hunter2", headers={"X-Request-ID": "abcd-1234"})
    assert response.headers["X-Request-ID"] == "abcd-1234"
    from bugtracker.observability import JsonFormatter

    entry = json.loads(JsonFormatter().format(caplog.records[-1]))
    assert entry["path"] == "/login" and "hunter2" not in json.dumps(entry)
    assert response.headers["Content-Security-Policy"].startswith("default-src 'self'")


def test_production_refuses_weak_secrets(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError):
        create_app({"APP_ENV": "production"})
    monkeypatch.setenv("SECRET_KEY", "change-me-" * 5)
    with pytest.raises(RuntimeError):
        create_app({"APP_ENV": "production"})


def test_cli(app):
    runner = app.test_cli_runner()
    created = runner.invoke(
        args=["create-user", "boss", "boss@example.com", "--password", PASSWORD]
    )
    assert "Created admin boss" in created.output
    weak = runner.invoke(args=["create-user", "b2", "b2@example.com", "--password", "short"])
    assert weak.exit_code != 0
    assert "5 sample issues" in runner.invoke(args=["seed-demo", "--password", PASSWORD]).output
    assert "already exists" in runner.invoke(args=["seed-demo", "--password", PASSWORD]).output
    assert "Re-embedded 5" in runner.invoke(args=["reindex"]).output
