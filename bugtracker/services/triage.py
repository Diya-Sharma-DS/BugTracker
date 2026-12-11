"""Connects the models to the database."""

import logging
import time
from pathlib import Path

from flask import current_app
from sqlalchemy import delete, select

from bugtracker import observability as obs
from bugtracker.errors import Conflict, NotFound
from bugtracker.extensions import db
from bugtracker.ml.classifier import TriageClassifier
from bugtracker.ml.dataset import load_split
from bugtracker.ml.duplicates import SHORTLIST, rerank
from bugtracker.ml.embeddings import get_embedder
from bugtracker.ml.taxonomy import issue_text
from bugtracker.models import (
    DuplicateCandidate,
    Issue,
    IssueEmbedding,
    TriagePrediction,
    utcnow,
)
from bugtracker.services.triage_policy import Policy, decide

log = logging.getLogger(__name__)
MAX_SUGGESTIONS = 5


class TriageEngine:
    """Loads the models once per process; reloads the classifier after retraining."""

    def __init__(self, config) -> None:
        self.config = config
        self._classifier: TriageClassifier | None = None
        self._loaded_mtime: float | None = None

    @property
    def embedder(self):
        return get_embedder(self.config["EMBEDDING_PROVIDER"], self.config["MINILM_DIR"])

    @property
    def classifier(self) -> TriageClassifier | None:
        path = Path(self.config["TRIAGE_MODEL_PATH"])
        if not path.is_file():
            return None
        mtime = path.stat().st_mtime
        if mtime != self._loaded_mtime:
            self._classifier = TriageClassifier.load(str(path), self.config["MINILM_DIR"])
            self._loaded_mtime = mtime
        return self._classifier

    @property
    def policy(self) -> Policy:
        return Policy(
            category_threshold=self.config["CATEGORY_THRESHOLD"],
            severity_threshold=self.config["SEVERITY_THRESHOLD"],
            auto_apply_severity=self.config["AUTO_APPLY_SEVERITY"],
            critical_flag_probability=self.config["CRITICAL_FLAG_PROBABILITY"],
        )

    def status(self) -> dict:
        try:
            _ = self.embedder
            classifier = self.classifier
        except Exception:
            log.exception("triage_unavailable")
            return {"status": "unavailable"}
        if classifier is None:
            return {"status": "unavailable", "reason": "no trained classifier"}
        return {"status": "ok", "model_version": classifier.version}


def engine() -> TriageEngine:
    return current_app.extensions["triage"]


def similar_issues(
    text: str, vector, exclude_id: int | None = None
) -> list[tuple[Issue, float]]:
    """Nearest neighbours from pgvector, re-ranked, above the suggestion threshold."""
    triage = engine()
    distance = IssueEmbedding.embedding.cosine_distance(vector)
    query = (
        select(Issue, distance.label("distance"))
        .join(IssueEmbedding, IssueEmbedding.issue_id == Issue.id)
        .where(IssueEmbedding.provider == triage.embedder.name)
        .order_by(distance)
        .limit(SHORTLIST)
    )
    if exclude_id is not None:
        query = query.where(Issue.id != exclude_id)
    rows = db.session.execute(query).unique().all()
    scores = rerank(
        text,
        [issue_text(issue.title, issue.description) for issue, _ in rows],
        [1.0 - d for _, d in rows],
    )
    ranked = sorted(
        ((issue, float(score)) for (issue, _), score in zip(rows, scores, strict=True)),
        key=lambda pair: -pair[1],
    )
    threshold = triage.config["DUPLICATE_THRESHOLD"]
    return [(i, s) for i, s in ranked[:MAX_SUGGESTIONS] if s >= threshold]


def preview(title: str, description: str) -> dict:
    """Analyse a draft without storing anything."""
    triage = engine()
    classifier = triage.classifier
    if classifier is None:
        raise Conflict("The triage model has not been trained yet")
    text = issue_text(title, description)
    vector = triage.embedder.encode([text])[0]
    return {
        "prediction": classifier.predict(text),
        "similar": similar_issues(text, vector),
    }


def analyse(issue: Issue) -> None:
    """Embed, classify and find duplicates for a saved issue.

    Runs in a savepoint: if a model fails, the bug report itself is still saved.
    """
    started = time.perf_counter()
    try:
        with db.session.begin_nested():
            _analyse(issue)
    except Exception:
        obs.TRIAGE_FAILURES.inc()
        log.exception("triage_failed", extra={"issue_id": issue.id})
    else:
        obs.TRIAGE_SECONDS.observe(time.perf_counter() - started)


def _analyse(issue: Issue) -> None:
    triage = engine()
    text = issue_text(issue.title, issue.description)
    vector = triage.embedder.encode([text])[0]
    db.session.merge(
        IssueEmbedding(issue_id=issue.id, provider=triage.embedder.name, embedding=vector)
    )

    # Refresh the suggestions, but keep anything a person has already judged.
    db.session.execute(
        delete(DuplicateCandidate).where(
            DuplicateCandidate.issue_id == issue.id, DuplicateCandidate.status == "suggested"
        )
    )
    for other, score in similar_issues(text, vector, exclude_id=issue.id):
        if db.session.get(DuplicateCandidate, (issue.id, other.id)) is None:
            db.session.add(
                DuplicateCandidate(issue_id=issue.id, candidate_id=other.id, score=score)
            )
            obs.DUPLICATE_SUGGESTIONS.inc()

    classifier = triage.classifier
    existing = db.session.get(TriagePrediction, issue.id)
    if classifier is None or (existing and existing.review_status != "pending"):
        return
    prediction = classifier.predict(text)
    # Values the model applied earlier are not "human choices": decide them afresh.
    applied_before = existing.auto_applied if existing else []
    decision = decide(
        prediction,
        None if "category" in applied_before else issue.category,
        None if "severity" in applied_before else issue.severity,
        triage.policy,
    )
    issue.category, issue.severity = decision.category, decision.severity
    row = existing or TriagePrediction(issue_id=issue.id)
    row.category = prediction.category
    row.category_confidence = prediction.category_confidence
    row.severity = prediction.severity
    row.severity_confidence = prediction.severity_confidence
    row.model_version = prediction.model_version
    row.needs_review = decision.needs_review
    row.review_reasons = decision.reasons
    row.auto_applied = decision.auto_applied
    issue.prediction = row
    obs.PREDICTIONS.labels("needs_review" if decision.needs_review else "auto").inc()


def review(user, issue: Issue, action: str, category: str | None, severity: str | None):
    prediction = issue.prediction
    if prediction is None:
        raise NotFound("This issue has no prediction to review")
    if action == "accept":
        category, severity = prediction.category, prediction.severity
    issue.category = category or issue.category
    issue.severity = severity or issue.severity
    prediction.review_status = "accepted" if action == "accept" else "overridden"
    close_review(user, prediction)
    obs.REVIEWS.labels(action).inc()
    db.session.commit()
    return issue


def close_review(user, prediction: TriagePrediction) -> None:
    prediction.needs_review = False
    prediction.auto_applied = []
    prediction.reviewed_by = user
    prediction.reviewed_at = utcnow()


def review_duplicate(issue: Issue, candidate_id: int, status: str) -> Issue:
    candidate = db.session.get(DuplicateCandidate, (issue.id, candidate_id))
    if candidate is None:
        raise NotFound("No such duplicate suggestion")
    if status == "confirmed":
        original = candidate.candidate
        # Point at the root report, and never create a cycle.
        seen = {issue.id}
        while original.duplicate_of_id is not None and original.id not in seen:
            seen.add(original.id)
            original = db.session.get(Issue, original.duplicate_of_id)
        if original.id == issue.id:
            raise Conflict("That report is already marked as a duplicate of this one")
        issue.duplicate_of_id = original.id
        issue.status, issue.closed_at = "closed", utcnow()
    elif candidate.status == "confirmed":
        issue.duplicate_of_id = None
    candidate.status = status
    db.session.commit()
    return issue


def retrain() -> dict:
    """Train on the seed set plus every label a person has reviewed.

    Unreviewed model output is deliberately excluded, so the model cannot teach itself.
    """
    config = current_app.config
    texts, categories, severities = load_split("seed")
    rows = db.session.scalars(
        select(Issue)
        .join(TriagePrediction)
        .where(
            TriagePrediction.review_status != "pending",
            Issue.category.is_not(None),
            Issue.severity.is_not(None),
        )
    ).unique()
    reviewed = 0
    for issue in rows:
        texts.append(issue_text(issue.title, issue.description))
        categories.append(issue.category)
        severities.append(issue.severity)
        reviewed += 1
    classifier = TriageClassifier(config["CLASSIFIER_FEATURES"], config["MINILM_DIR"])
    classifier.fit(texts, categories, severities).save(config["TRIAGE_MODEL_PATH"])
    return {"version": classifier.version, "examples": len(texts), "reviewed": reviewed}
