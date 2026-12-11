"""The label sets shared by the database, the API and the models."""

CATEGORIES = ("UI", "Backend", "Performance", "Security", "Database", "API", "Other")
SEVERITIES = ("low", "medium", "high", "critical")
STATUSES = ("open", "progress", "closed")


def issue_text(title: str, description: str) -> str:
    """The single text representation used for training and inference."""
    return f"{title.strip()}\n{description.strip()}"
