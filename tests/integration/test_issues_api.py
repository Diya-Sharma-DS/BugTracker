import io

import pytest


def test_create_read_update_delete(client, auth, make_issue):
    issue = make_issue(severity="high", category="Performance")
    url = f"/api/v1/issues/{issue['id']}"
    assert issue["status"] == "open"
    assert client.get(url, headers=auth("other")).json["title"] == issue["title"]
    updated = client.patch(url, json={"status": "progress"}, headers=auth("dev"))
    assert updated.json["status"] == "progress"
    assert client.delete(url, headers=auth("admin")).status_code == 204
    assert client.get(url, headers=auth("admin")).status_code == 404


@pytest.mark.parametrize(
    "method,path",
    [
        ("get", "/issues"),
        ("post", "/issues"),
        ("get", "/issues/1"),
        ("patch", "/issues/1"),
        ("delete", "/issues/1"),
        ("get", "/stats"),
        ("get", "/users"),
        ("get", "/issues/export.csv"),
        ("post", "/triage/preview"),
        ("post", "/issues/1/triage/review"),
    ],
)
def test_anonymous_requests_are_refused(client, method, path):
    assert getattr(client, method)(f"/api/v1{path}").status_code == 401


@pytest.mark.parametrize(
    "user,method,path,body",
    [
        ("reporter", "patch", "/issues/1", {"status": "closed"}),
        ("reporter", "patch", "/issues/1", {"severity": "critical"}),
        ("other", "patch", "/issues/1", {"title": "Hijacked title"}),
        ("reporter", "delete", "/issues/1", None),
        ("dev", "delete", "/issues/1", None),
        ("reporter", "post", "/issues/1/triage/review", {"action": "accept"}),
        ("reporter", "get", "/issues/export.csv", None),
        ("dev", "get", "/users", None),
        ("dev", "patch", "/users/3", {"role": "admin"}),
    ],
)
def test_role_restrictions(client, auth, make_issue, user, method, path, body):
    make_issue()
    response = client.open(f"/api/v1{path}", method=method, json=body, headers=auth(user))
    assert response.status_code == 403


def test_owner_may_edit_own_open_report(client, auth, make_issue):
    issue = make_issue()
    response = client.patch(
        f"/api/v1/issues/{issue['id']}",
        json={"title": "Search is slow on big sets"},
        headers=auth("reporter"),
    )
    assert response.status_code == 200


def test_assignment_needs_a_staff_member(client, auth, accounts, make_issue):
    url = f"/api/v1/issues/{make_issue()['id']}"
    bad = client.patch(url, json={"assignee_id": accounts["other"]}, headers=auth("dev"))
    assert bad.status_code == 422
    good = client.patch(url, json={"assignee_id": accounts["dev"]}, headers=auth("dev"))
    assert good.json["assignee"]["username"] == "dev"
    cleared = client.patch(url, json={"assignee_id": None}, headers=auth("dev"))
    assert cleared.json["assignee"] is None


def test_invalid_status_transition(client, auth, make_issue):
    url = f"/api/v1/issues/{make_issue()['id']}"
    client.patch(url, json={"status": "closed"}, headers=auth("dev"))
    response = client.patch(url, json={"status": "progress"}, headers=auth("dev"))
    assert response.status_code == 409


def test_pagination_sorting_and_filtering(client, auth, make_issue):
    for severity, title in [
        ("low", "Alpha 100% issue"),
        ("critical", "Bravo issue"),
        ("medium", "Charlie issue"),
    ]:
        make_issue(title=title, severity=severity, category="UI")
    make_issue(title="Delta issue", severity="high", category="API")

    def get(query):
        return client.get(f"/api/v1/issues?{query}", headers=auth("dev")).json

    first = get("per_page=3&sort=title")
    assert (first["total"], first["pages"], len(first["items"])) == (4, 2, 3)
    assert get("per_page=3&sort=title&page=2")["items"][0]["title"] == "Delta issue"
    assert get("page=9")["items"] == []
    ranked = [i["severity"] for i in get("sort=-severity")["items"]]
    assert ranked == ["critical", "high", "medium", "low"]
    assert get("category=API")["total"] == 1
    assert get("q=100%25")["total"] == 1  # % is literal, not a wildcard
    assert get("q=%27%20OR%201%3D1--")["total"] == 0
    assert get("unassigned=true&status=open")["total"] == 4


@pytest.mark.parametrize("query", ["per_page=1000", "page=-1", "sort=x", "foo=1"])
def test_bad_query_parameters(client, auth, query):
    response = client.get(f"/api/v1/issues?{query}", headers=auth("dev"))
    assert response.status_code == 422


def test_comments(client, auth, make_issue):
    base = f"/api/v1/issues/{make_issue()['id']}/comments"
    created = client.post(base, json={"body": "Me too"}, headers=auth("other"))
    assert created.status_code == 201
    assert len(client.get(base, headers=auth("dev")).json["items"]) == 1
    url = f"/api/v1/comments/{created.json['id']}"
    assert client.delete(url, headers=auth("reporter")).status_code == 403
    assert client.delete(url, headers=auth("other")).status_code == 204
    assert client.delete(url, headers=auth("other")).status_code == 404
    assert client.post(base, json={"body": " "}, headers=auth("dev")).status_code == 422


def upload(client, headers, issue_id, name, data=b"log line"):
    return client.post(
        f"/api/v1/issues/{issue_id}/attachments",
        data={"file": (io.BytesIO(data), name)},
        headers=headers,
    )


def test_attachments(app, client, auth, make_issue):
    issue_id = make_issue()["id"]
    created = upload(client, auth("reporter"), issue_id, "../../etc/server.log")
    assert created.status_code == 201
    assert created.json["filename"] == "server.log"
    download = client.get(f"/api/v1/attachments/{created.json['id']}", headers=auth("dev"))
    assert download.data == b"log line"
    assert download.headers["Content-Disposition"].startswith("attachment")
    assert upload(client, auth("reporter"), issue_id, "x.html").status_code == 422
    assert upload(client, auth("reporter"), issue_id, "x.log", b"").status_code == 422
    assert upload(client, auth("other"), issue_id, "x.log").status_code == 403
    huge = b"x" * (app.config["MAX_CONTENT_LENGTH"] + 1)
    assert upload(client, auth("reporter"), issue_id, "x.log", huge).status_code == 413


def test_export_and_stats(client, auth, make_issue):
    make_issue(title="=HYPERLINK(1), with comma")
    export = client.get("/api/v1/issues/export.csv", headers=auth("dev"))
    assert '"\'=HYPERLINK(1), with comma"' in export.text
    stats = client.get("/api/v1/stats", headers=auth("reporter")).json
    assert stats["total"] == stats["by_status"]["open"] == 1


def test_last_admin_is_protected_and_deactivation_ends_sessions(client, auth, accounts):
    me = f"/api/v1/users/{accounts['admin']}"
    response = client.patch(me, json={"role": "developer"}, headers=auth("admin"))
    assert response.status_code == 409
    dev_headers = auth("dev")
    client.patch(
        f"/api/v1/users/{accounts['dev']}",
        json={"is_active": False},
        headers=auth("admin"),
    )
    assert client.get("/api/v1/auth/me", headers=dev_headers).status_code == 401
