"""What may be done with a model's prediction. Pure functions, no database.

Rules, in order of importance:
1. A value a person chose is never overwritten.
2. "critical" is never applied by a model, whatever its confidence.
3. Severity is only a suggestion unless AUTO_APPLY_SEVERITY is switched on, because
   evaluation showed its confidence does not predict whether it is right.
4. Anything not applied, or disputed, is queued for human review.
"""

from dataclasses import dataclass, field

from bugtracker.ml.classifier import Prediction


@dataclass(frozen=True)
class Policy:
    category_threshold: float = 0.5
    severity_threshold: float = 0.6
    auto_apply_severity: bool = False
    critical_flag_probability: float = 0.25


@dataclass
class Decision:
    category: str | None
    severity: str | None
    auto_applied: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)

    @property
    def needs_review(self) -> bool:
        return bool(self.reasons)


def decide(
    prediction: Prediction, category: str | None, severity: str | None, policy: Policy
) -> Decision:
    decision = Decision(category, severity)

    confident = prediction.category_confidence >= policy.category_threshold
    if category is None:
        if confident:
            decision.category = prediction.category
            decision.auto_applied.append("category")
        else:
            decision.reasons.append("Low confidence in the category")
    elif confident and prediction.category != category:
        decision.reasons.append(f"Model suggests category {prediction.category}")

    possible_critical = (
        prediction.severity == "critical"
        or prediction.critical_probability >= policy.critical_flag_probability
    )
    if possible_critical and severity != "critical":
        decision.reasons.append("Possibly critical: a person must decide")
    elif severity is None:
        if (
            policy.auto_apply_severity
            and prediction.severity != "critical"
            and prediction.severity_confidence >= policy.severity_threshold
        ):
            decision.severity = prediction.severity
            decision.auto_applied.append("severity")
        else:
            decision.reasons.append("Severity suggestion needs confirmation")
    return decision
