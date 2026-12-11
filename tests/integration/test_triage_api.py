from bugtracker.services import triage

INJECTION = {
    "title": "SQL injection on login form",
    "description": "Entering a quote and OR 1=1 signs in as administrator.",
}


def review(client, headers, issue_id, **body):
    return client.post(f"/api/v1/issues/{issue_id}/triage/review", json=body, headers=headers)


def test_new_issue_gets_a_prediction_with_confidence(make_issue):
    result = make_issue()["triage"]["prediction"]
    assert 0 < result["category"]["confidence"] <= 1
    assert 0 < result["severity"]["confidence"] <= 1
    assert result["review_status"] == "pending"


def test_critical_is_never_assigned_by_the_model(make_issue):
    issue = make_issue(**INJECTION)
    assert issue["severity"] is None
    assert issue["triage"]["prediction"]["needs_review"] is True


def test_accept_applies_the_suggestion(client, auth, make_issue):
    issue = make_issue(**INJECTION)
    suggested = issue["triage"]["prediction"]
    body = review(client, auth("dev"), issue["id"], action="accept").json
    assert body["severity"] == suggested["severity"]["value"]
    assert body["category"] == suggested["category"]["value"]
    assert body["triage"]["prediction"]["review_status"] == "accepted"
    assert body["triage"]["prediction"]["needs_review"] is False


def test_override_and_manual_edit(client, auth, make_issue):
    first = make_issue()
    body = review(client, auth("dev"), first["id"], action="override", severity="low").json
    assert body["severity"] == "low"
    assert body["triage"]["prediction"]["review_status"] == "overridden"

    second = make_issue(title="Another slow page")
    patched = client.patch(
        f"/api/v1/issues/{second['id']}",
        json={"severity": "critical"},
        headers=auth("dev"),
    )
    assert patched.json["triage"]["prediction"]["needs_review"] is False


def test_review_queue_filter(client, auth, make_issue):
    issue = make_issue()
    url = "/api/v1/issues?needs_review=true"
    assert client.get(url, headers=auth("dev")).json["total"] == 1
    review(client, auth("dev"), issue["id"], action="accept")
    assert client.get(url, headers=auth("dev")).json["total"] == 0


def test_duplicates_are_suggested_then_confirmed(client, auth, make_issue):
    original = make_issue()
    make_issue(title="Printer jam", description="The office printer jams on thick paper.")
    copy = make_issue()
    suggestions = copy["triage"]["duplicates"]
    assert [d["issue_id"] for d in suggestions] == [original["id"]]
    assert copy["status"] == "open"  # suggesting never closes anything

    url = f"/api/v1/issues/{copy['id']}/duplicates/{original['id']}"
    confirmed = client.patch(url, json={"status": "confirmed"}, headers=auth("dev"))
    assert confirmed.json["status"] == "closed"
    assert confirmed.json["duplicate_of_id"] == original["id"]
    undone = client.patch(url, json={"status": "rejected"}, headers=auth("dev"))
    assert undone.json["duplicate_of_id"] is None


def test_unknown_duplicate_pair(client, auth, make_issue):
    issue = make_issue()
    response = client.patch(
        f"/api/v1/issues/{issue['id']}/duplicates/999",
        json={"status": "confirmed"},
        headers=auth("dev"),
    )
    assert response.status_code == 404


def test_preview_stores_nothing(client, auth, make_issue):
    make_issue()
    draft = {
        "title": "Search results are very slow",
        "description": "Searching takes ten seconds to respond.",
    }
    response = client.post("/api/v1/triage/preview", json=draft, headers=auth("reporter"))
    assert response.status_code == 200
    assert response.json["duplicates"]
    assert client.get("/api/v1/issues", headers=auth("dev")).json["total"] == 1


def test_model_failure_does_not_lose_the_bug_report(make_issue, monkeypatch):
    def broken(self, texts):
        raise RuntimeError("model crashed")

    monkeypatch.setattr("bugtracker.ml.embeddings.HashingEmbedder.encode", broken)
    issue = make_issue()
    assert issue["id"]
    assert issue["triage"] == {"prediction": None, "duplicates": []}


def test_retraining_uses_only_reviewed_labels(app, client, auth, make_issue):
    reviewed = make_issue()
    make_issue(title="Unreviewed one", category="UI", severity="low")
    review(
        client,
        auth("dev"),
        reviewed["id"],
        action="override",
        category="Database",
        severity="low",
    )
    with app.app_context():
        assert triage.retrain()["reviewed"] == 1
