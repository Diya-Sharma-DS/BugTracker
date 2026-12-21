"""The dashboard widgets and the Users page."""

from datetime import timedelta

from bugtracker.models import utcnow
from tests.conftest import PASSWORD


def day(offset: int = 0) -> str:
    return (utcnow().date() + timedelta(days=offset)).isoformat()


def login(client, name):
    response = client.post("/login", data={"username": name, "password": PASSWORD})
    assert response.status_code == 302


def schedule(client, bug_id, offset):
    response = client.post(f"/bug/{bug_id}/schedule", data={"due_date": day(offset)})
    assert response.status_code == 200


def test_an_empty_dashboard_explains_itself(client, accounts):
    login(client, "reporter")
    page = client.get("/dashboard").text
    assert "Hello, reporter" in page and "No bugs yet" in page
    assert "Nothing is overdue or due in the next 7 days." in page
    assert "Export to CSV" not in page  # reporters never get the export


def test_the_dashboard_summarises_the_workspace(client, accounts, make_issue):
    make_issue()
    login(client, "admin")
    page = client.get("/dashboard").text
    assert "1 bug across the workspace" in page
    assert "conic-gradient" in page  # the status ring
    assert 'href="/bugs?severity=critical"' in page and 'href="/bugs?category=UI"' in page


def test_the_attention_list_shows_overdue_and_soon_but_not_closed_or_far_off(
    client, accounts, make_issue
):
    titles = ("Overdue login failure", "Due this week export", "Due next month report")
    for title in (*titles, "Closed and late"):
        make_issue(title=title)
    login(client, "dev")
    for bug_id, offset in ((1, -2), (2, 3), (3, 30), (4, -5)):
        schedule(client, bug_id, offset)
    assert client.post("/bug/4/move", data={"status": "closed"}).status_code == 200
    page = client.get("/dashboard").text
    attention = page[page.index('id="attention"') : page.index('id="recent"')]
    assert "Overdue login failure" in attention and "Due this week export" in attention
    assert "Due next month report" not in attention and "Closed and late" not in attention
    assert attention.index("Overdue login failure") < attention.index("Due this week export")
    assert 'href="/bugs?overdue=true"' in attention  # View overdue


def test_the_attention_list_is_capped(client, accounts, make_issue):
    for number in range(8):
        make_issue(title=f"Late bug number {number}")
    login(client, "dev")
    for bug_id in range(1, 9):
        schedule(client, bug_id, -1)
    page = client.get("/dashboard").text
    attention = page[page.index('id="attention"') : page.index('id="recent"')]
    assert attention.count('class="bug-item"') == 6


def test_only_staff_get_the_review_link(client, accounts):
    login(client, "reporter")
    assert 'href="/bugs?needs_review=true"' not in client.get("/dashboard").text
    login(client, "dev")
    assert 'href="/bugs?needs_review=true"' in client.get("/dashboard").text


def test_users_page_puts_each_users_controls_in_one_row(client, accounts):
    login(client, "admin")
    page = client.get("/users").text
    assert page.count('class="role-form"') == 4 and page.count('class="access-form"') == 4
    assert page.count("Save role") == 4 and page.count("Deactivate") == 4
    assert "Reactivate" not in page and "Inactive" not in page


def test_a_deactivated_user_is_marked_and_can_be_reactivated(client, accounts):
    login(client, "admin")
    response = client.post(f"/users/{accounts['other']}", data={"is_active": "false"})
    assert response.status_code == 302
    page = client.get("/users").text
    assert "Inactive" in page and page.count("Reactivate") == 1
    assert page.count("Deactivate") == 3
