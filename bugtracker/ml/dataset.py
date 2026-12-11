"""Loads the hand-written seed data shipped with the project."""

from pathlib import Path

from bugtracker.ml.taxonomy import CATEGORIES, SEVERITIES, issue_text

DATA_DIR = Path(__file__).parent / "data"


def load_split(name: str) -> tuple[list[str], list[str], list[str]]:
    """Return (texts, categories, severities) for ``seed`` or ``holdout``."""
    texts, categories, severities = [], [], []
    for number, line in enumerate(
        (DATA_DIR / f"{name}.psv").read_text("utf-8").splitlines(), 1
    ):
        if not line.strip() or line.startswith("#"):
            continue
        category, severity, title, description = line.split("|")
        if category not in CATEGORIES or severity not in SEVERITIES:
            raise ValueError(f"{name}.psv line {number}: unknown label")
        texts.append(issue_text(title, description))
        categories.append(category)
        severities.append(severity)
    return texts, categories, severities
