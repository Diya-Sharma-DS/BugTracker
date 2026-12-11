"""Keyword-rule triage: the simple baseline that every model has to beat."""

import re

CATEGORY_KEYWORDS = {
    "UI": "button page screen layout css display modal icon font colour color align menu "
    "dropdown mobile theme scroll tooltip form",
    "Backend": "server exception crash job worker cron queue email service background "
    "scheduler webhook traceback",
    "Performance": "slow latency timeout memory cpu lag freeze performance seconds leak spike",
    "Security": "password login token xss injection csrf permission unauthorised unauthorized "
    "vulnerability exposed encryption session secret",
    "Database": "database sql query table migration index deadlock postgres row column "
    "constraint transaction backup",
    "API": "api endpoint rest json request response status payload header graphql client",
}
SEVERITY_KEYWORDS = {
    "critical": ["data loss", "outage", "down", "breach", "all users", "production", "corrupt"],
    "high": ["crash", "fails", "cannot", "unable", "broken", "error"],
    "low": ["typo", "cosmetic", "minor", "alignment", "spelling", "slightly", "suggestion"],
}


def _contains(text: str, term: str) -> bool:
    return re.search(rf"\b{re.escape(term)}\b", text) is not None


def keyword_category(text: str) -> str:
    text = text.lower()
    scores = {
        category: sum(_contains(text, word) for word in words.split())
        for category, words in CATEGORY_KEYWORDS.items()
    }
    best = max(scores, key=scores.get)
    return best if scores[best] else "Other"


def keyword_severity(text: str) -> str:
    text = text.lower()
    for severity in ("critical", "high", "low"):
        if any(_contains(text, term) for term in SEVERITY_KEYWORDS[severity]):
            return severity
    return "medium"
