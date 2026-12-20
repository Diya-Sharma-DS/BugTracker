"""The board (table and kanban views) and the endpoint that moves a bug between columns."""

import re

from tests.conftest import PASSWORD


def login(client, name, **extra):
    response = client.post("/login", data={"username": name, "password": PASSWORD} | extra)
    assert response.status_code == 302


def csrf_token(client, path="/login"):
    page = client.get(path).text
    return re.search(r'name="csrf-token" content="([^"]+)"', page).group(1)


def test_table_groups_bugs_by_status(client, accounts, make_issue):
    make_issue(title="First bug to fix")
    make_issue(title="Second bug to fix")
    login(client, "admin")
    assert client.post("/bug/2/move", data={"status": "progress"}).json["ok"] is True

    page = client.get("/bugs").text
    assert page.index("group-open") < page.index("group-progress") < page.index("group-closed")
    open_group = page[page.index("group-open") : page.index("group-progress")]
    progress_group = page[page.index("group-progress") : page.index("group-closed")]
    assert "First bug to fix" in open_group and "Second bug to fix" not in open_group
    assert "Second bug to fix" in progress_group


def test_status_filter_shows_only_that_group(client, accounts, make_issue):
    make_issue()
    login(client, "admin")
    page = client.get("/bugs?status=closed").text
    assert "group-closed" in page
    assert "group-open" not in page and "group-progress" not in page


def test_kanban_view_and_tabs_keep_the_filters(client, accounts, make_issue):
    make_issue()
    login(client, "dev")
    page = client.get("/bugs?view=kanban&severity=low").text
    assert 'class="kanban"' in page and "data-transitions=" in page
    assert page.count('data-drop-status="') == 3
    assert 'draggable="true"' not in client.get("/bugs").text  # table view has no cards
    assert "/bugs?severity=low" in page  # the Table tab keeps the filter, drops the view


def test_move_changes_status_and_answers_json(client, accounts, make_issue):
    make_issue()
    login(client, "dev")
    response = client.post("/bug/1/move", data={"status": "progress"})
    assert response.status_code == 200
    assert response.json == {
        "ok": True,
        "status": "progress",
        "message": "Bug #1 moved to In Progress",
    }
    assert 'data-current="progress"' in client.get("/bugs").text


def test_move_follows_the_transition_rules(client, accounts, make_issue):
    make_issue()
    login(client, "dev")
    assert client.post("/bug/1/move", data={"status": "closed"}).status_code == 200
    # A closed bug can only be reopened, never put straight into progress.
    response = client.post("/bug/1/move", data={"status": "progress"})
    assert response.status_code == 409
    assert response.json["ok"] is False and "closed to progress" in response.json["message"]
    assert client.post("/bug/1/move", data={"status": "open"}).status_code == 200


def test_move_rejects_bad_input(client, accounts, make_issue):
    make_issue()
    login(client, "dev")
    for data in ({}, {"status": ""}, {"status": "done"}):
        response = client.post("/bug/1/move", data=data)
        assert response.status_code == 422 and response.json["ok"] is False
    assert client.post("/bug/99/move", data={"status": "closed"}).status_code == 404


def test_move_is_for_staff_only(client, accounts, make_issue):
    make_issue()
    assert (
        client.post("/bug/1/move", data={"status": "closed"}).status_code == 302
    )  # signed out
    login(client, "reporter")
    assert client.post("/bug/1/move", data={"status": "closed"}).status_code == 403
    page = client.get("/bugs").text
    assert "data-move-url" not in page  # no status menus for reporters
    assert 'draggable="true"' not in client.get("/bugs?view=kanban").text
    login(client, "dev")
    assert 'data-current="open"' in client.get("/bugs").text
    assert 'draggable="true"' in client.get("/bugs?view=kanban").text


def test_sidebar_shortcuts_filter_the_board(client, accounts, make_issue):
    make_issue(title="Reported by the reporter")
    login(client, "dev")
    dev, reporter = accounts["dev"], accounts["reporter"]
    title = "Reported by the reporter"
    assert title not in client.get(f"/bugs?reporter_id={dev}").text
    assert title in client.get(f"/bugs?reporter_id={reporter}").text
    assert title not in client.get(f"/bugs?assigned={dev}").text
    assert client.get("/bugs?needs_review=true").status_code == 200


def test_navigation_matches_the_role(client, accounts):
    login(client, "reporter")
    page = client.get("/dashboard").text
    assert "Reported by me" in page
    assert "Assigned to me" not in page and "Users" not in page and "Export to CSV" not in page
    login(client, "admin")
    page = client.get("/dashboard").text
    assert "Assigned to me" in page and "Users" in page and "Export to CSV" in page


def test_the_move_endpoint_accepts_the_csrf_header(
    app, client, accounts, make_issue, monkeypatch
):
    """The browser sends the token from the page's meta tag in X-CSRFToken."""
    make_issue()
    monkeypatch.setitem(app.config, "WTF_CSRF_ENABLED", True)
    login(client, "dev", csrf_token=csrf_token(client))
    url = "/bug/1/move"
    assert client.post(url, data={"status": "progress"}).status_code == 400  # no token
    response = client.post(
        url, data={"status": "progress"}, headers={"X-CSRFToken": csrf_token(client, "/bugs")}
    )
    assert response.status_code == 200 and response.json["ok"] is True
