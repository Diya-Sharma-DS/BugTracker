import pytest

from bugtracker.ml.classifier import Prediction
from bugtracker.services.triage_policy import Policy, decide


def prediction(**changes):
    values = {
        "category": "UI",
        "category_confidence": 0.9,
        "severity": "low",
        "severity_confidence": 0.9,
        "critical_probability": 0.01,
        "model_version": "test",
    }
    return Prediction(**(values | changes))


def test_confident_category_is_applied_and_severity_is_only_suggested():
    decision = decide(prediction(), None, None, Policy())
    assert (decision.category, decision.severity) == ("UI", None)
    assert decision.auto_applied == ["category"]
    assert decision.needs_review


def test_low_confidence_applies_nothing():
    decision = decide(prediction(category_confidence=0.49), None, "low", Policy())
    assert decision.category is None
    assert decision.needs_review


@pytest.mark.parametrize("confidence", [0.3, 0.99, 1.0])
def test_critical_is_never_applied_even_when_certain(confidence):
    policy = Policy(auto_apply_severity=True, severity_threshold=0.0)
    decision = decide(
        prediction(severity="critical", severity_confidence=confidence), None, None, policy
    )
    assert decision.severity is None
    assert "Possibly critical" in " ".join(decision.reasons)


def test_meaningful_critical_probability_blocks_a_lower_suggestion():
    policy = Policy(auto_apply_severity=True)
    decision = decide(prediction(critical_probability=0.3), None, None, policy)
    assert decision.severity is None
    assert decision.needs_review


def test_severity_can_be_auto_applied_when_enabled():
    decision = decide(prediction(), None, None, Policy(auto_apply_severity=True))
    assert decision.severity == "low"
    assert not decision.needs_review


def test_human_choices_are_never_overwritten():
    decision = decide(prediction(), "Database", "critical", Policy())
    assert (decision.category, decision.severity) == ("Database", "critical")
    assert decision.auto_applied == []
    assert decision.reasons == ["Model suggests category UI"]


def test_agreement_with_the_reporter_needs_no_review():
    assert not decide(prediction(), "UI", "low", Policy()).needs_review
