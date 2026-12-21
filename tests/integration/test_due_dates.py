"""Due dates, the overdue flag and the calendar view."""

from datetime import timedelta

import pytest
from flask_migrate import downgrade, upgrade
from sqlalchemy import inspect

from bugtracker.extensions import db
from bugtracker.models import utcnow
from tests.conftest import PASSWORD


def day(offset: int = 0) -> str:
    return (utcnow().date() + timedelta(days=offset)).isoformat()


def login(client, name):
    response = client.post("/login", data={"username": name, "password": PASSWORD})
    assert response.status_code == 302


def patch(client, auth, issue_id, user="dev", **fields):
    return client.patch(f"/api/v1/issues/{issue_id}", json=fields, headers=auth(user))


# ---------- the API ----------


def test_staff_can_set_and_clear_a_due_date(client, auth, make_issue):
    issue = make_issue()
    assert issue["due_date"] is None and issue["overdue"] is False
    response = patch(client, auth, issue["id"], due_date=day(5))
    assert response.status_code == 200
    assert response.json["due_date"] == day(5) and response.json["overdue"] is False
    cleared = patch(client, auth, issue["id"], due_date=None)
    assert cleared.status_code == 200 and cleared.json["due_date"] is None


def test_reporters_cannot_set_due_dates(client, auth, make_issue):
    issue = make_issue()
    assert patch(client, auth, issue["id"], "reporter", due_date=day(5)).status_code == 403
    assert patch(client, auth, issue["id"], "other", due_date=day(5)).status_code == 403


@pytest.mark.parametrize("value", ["not a date", "1999-12-31", "2101-01-01", "2026-02-30"])
def test_bad_due_dates_are_rejected(client, auth, make_issue, value):
    issue = make_issue()
    assert patch(client, auth, issue["id"], due_date=value).status_code == 422


def test_overdue_means_past_due_and_not_closed(client, auth, make_issue):
    issue = make_issue()
    assert patch(client, auth, issue["id"], due_date=day(-1)).json["overdue"] is True
    due_today = patch(client, auth, issue["id"], due_date=day(0))
    assert due_today.json["overdue"] is False
    patch(client, auth, issue["id"], due_date=day(-3))
    closed = patch(client, auth, issue["id"], status="closed")
    assert closed.json["due_date"] == day(-3) and closed.json["overdue"] is False


def test_filtering_and_sorting_by_due_date(client, auth, make_issue):
    later, none, soon, past = (make_issue()["id"] for _ in range(4))
    patch(client, auth, later, due_date=day(9))
    patch(client, auth, soon, due_date=day(2))
    patch(client, auth, past, due_date=day(-2))

    def ids(query):
        items = client.get(f"/api/v1/issues?{query}", headers=auth("dev")).json["items"]
        return [item["id"] for item in items]

    assert ids("sort=due_date") == [past, soon, later, none]
    assert ids("sort=-due_date") == [later, soon, past, none]  # no due date is always last
    assert ids("overdue=true") == [past]
    assert ids("unscheduled=true") == [none]
    assert ids(f"due_from={day(0)}&due_to={day(5)}") == [soon]


def test_stats_and_export_know_about_due_dates(client, auth, make_issue):
    issue = make_issue()
    assert client.get("/api/v1/stats", headers=auth("reporter")).json["overdue"] == 0
    patch(client, auth, issue["id"], due_date=day(-1))
    assert client.get("/api/v1/stats", headers=auth("reporter")).json["overdue"] == 1
    export = client.get("/api/v1/issues/export.csv", headers=auth("dev")).text
    assert export.splitlines()[0].endswith("Due Date") and day(-1) in export


# ---------- the web pages ----------


def test_schedule_endpoint_sets_and_clears_the_date(client, accounts, make_issue):
    make_issue()
    login(client, "dev")
    response = client.post("/bug/1/schedule", data={"due_date": day(3)})
    assert response.status_code == 200
    assert response.json["ok"] is True and response.json["due_date"] == day(3)
    assert "is due" in response.json["message"]
    cleared = client.post("/bug/1/schedule", data={"due_date": ""})
    assert cleared.json == {
        "ok": True,
        "due_date": None,
        "message": "Bug #1 no longer has a due date",
    }


def test_schedule_endpoint_rejects_bad_input_and_reporters(client, accounts, make_issue):
    make_issue()
    assert client.post("/bug/1/schedule", data={"due_date": day(1)}).status_code == 302
    login(client, "reporter")
    assert client.post("/bug/1/schedule", data={"due_date": day(1)}).status_code == 403
    login(client, "dev")
    for value in ("tomorrow", "1999-01-01", "2026-02-30"):
        response = client.post("/bug/1/schedule", data={"due_date": value})
        assert response.status_code == 422 and response.json["ok"] is False
    assert client.post("/bug/99/schedule", data={"due_date": day(1)}).status_code == 404


def test_the_detail_page_sets_the_due_date(client, accounts, make_issue):
    make_issue()
    login(client, "dev")
    assert client.post("/bug/1/due", data={"due_date": day(4)}).status_code == 302
    assert f'value="{day(4)}"' in client.get("/bug/1").text
    client.post("/bug/1/due", data={"due_date": ""})
    assert f'value="{day(4)}"' not in client.get("/bug/1").text
    login(client, "reporter")
    assert client.post("/bug/1/due", data={"due_date": day(4)}).status_code == 403
    assert 'name="due_date"' not in client.get("/bug/1").text


def test_table_shows_due_dates_and_flags_overdue_bugs(client, accounts, make_issue):
    make_issue()
    login(client, "dev")
    client.post("/bug/1/schedule", data={"due_date": day(-2)})
    flag = '<span class="due-flag">Overdue</span>'
    page = client.get("/bugs").text
    assert "<th>Due</th>" in page and 'data-schedule-url="/bug/1/schedule"' in page
    assert f'value="{day(-2)}"' in page and flag in page
    login(client, "reporter")
    page = client.get("/bugs").text
    assert "data-schedule-url" not in page and flag in page  # reporters read, not edit
    login(client, "dev")
    client.post("/bug/1/schedule", data={"due_date": day(2)})
    assert flag not in client.get("/bugs").text


def test_overdue_bugs_are_flagged_on_kanban_cards(client, accounts, make_issue):
    make_issue()
    login(client, "dev")
    client.post("/bug/1/schedule", data={"due_date": day(-1)})
    assert 'class="chip due-chip due-overdue"' in client.get("/bugs?view=kanban").text


def test_the_overdue_filter_and_shortcuts(client, accounts, make_issue):
    make_issue(title="Late bug that is overdue")
    make_issue(title="Early bug that is fine")
    login(client, "dev")
    client.post("/bug/1/schedule", data={"due_date": day(-1)})
    client.post("/bug/2/schedule", data={"due_date": day(1)})
    page = client.get("/bugs?overdue=true").text
    assert "Late bug that is overdue" in page and "Early bug that is fine" not in page
    assert "/bugs?overdue=true" in client.get("/dashboard").text  # the card and sidebar link


def test_calendar_places_bugs_on_their_due_day(client, accounts, make_issue):
    make_issue(title="Scheduled for today")
    make_issue(title="Not scheduled yet")
    login(client, "dev")
    client.post("/bug/1/schedule", data={"due_date": day(0)})
    page = client.get("/bugs?view=calendar").text
    list_start = page.index('class="cal-unscheduled"')
    cell = page.index(f'data-drop-date="{day(0)}"')
    assert cell < page.index("Scheduled for today") < list_start
    waiting = page[list_start:]
    assert "Not scheduled yet" in waiting and "Scheduled for today" not in waiting
    assert utcnow().strftime("%B %Y") in page
    assert page.count("data-drop-date=") >= 29  # at least four weeks, plus the list


def test_calendar_month_parameter_and_navigation(client, accounts):
    login(client, "dev")
    page = client.get("/bugs?view=calendar&month=2030-01&severity=high").text
    assert "January 2030" in page
    assert 'name="month" value="2030-01"' in page  # changing a filter keeps the month
    assert "month=2030-02" in page and "month=2029-12" in page
    for bad in ("garbage", "2030-13", "1999-01", "2030-01-05"):
        response = client.get(f"/bugs?view=calendar&month={bad}")
        assert response.status_code == 200 and utcnow().strftime("%B %Y") in response.text


def test_only_staff_can_drag_in_the_calendar(client, accounts, make_issue):
    make_issue()
    login(client, "dev")
    client.post("/bug/1/schedule", data={"due_date": day(0)})
    assert 'draggable="true"' in client.get("/bugs?view=calendar").text
    login(client, "reporter")
    page = client.get("/bugs?view=calendar").text
    assert 'draggable="true"' not in page and "data-schedule-url" not in page
    assert "Calendar" in page  # they can still look


def test_the_due_date_migration_can_be_reversed(ctx):
    def columns():
        return {column["name"] for column in inspect(db.engine).get_columns("issues")}

    db.session.remove()  # no open transaction may hold a lock while the table changes
    try:
        downgrade(revision="0001")
        assert "due_date" not in columns()
    finally:
        upgrade()
    assert "due_date" in columns()
