"""All settings come from environment variables; secrets have no production default."""

import os
import secrets

WEAK = ("change-me", "changeme", "secret", "replace")


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def _secret(name: str, production: bool) -> str:
    value = os.getenv(name, "")
    if production:
        if len(value) < 32 or value.lower().startswith(WEAK):
            raise RuntimeError(f"{name} must be set to a random value of 32+ characters")
        return value
    # Development/test: random per process, so nothing guessable is ever shipped.
    return value or secrets.token_hex(32)


def load_config(overrides: dict | None = None) -> dict:
    environment = (overrides or {}).get("APP_ENV") or os.getenv("APP_ENV", "development")
    production = environment == "production"
    provider = os.getenv("EMBEDDING_PROVIDER", "minilm")
    config = {
        "APP_ENV": environment,
        "TESTING": environment == "testing",
        "SECRET_KEY": _secret("SECRET_KEY", production),
        "JWT_SECRET": _secret("JWT_SECRET", production),
        "SQLALCHEMY_DATABASE_URI": os.getenv(
            "DATABASE_URL",
            "postgresql+psycopg://bugtracker:bugtracker@localhost:5432/bugtracker",
        ),
        "SQLALCHEMY_ENGINE_OPTIONS": {"pool_pre_ping": True},
        "ACCESS_TOKEN_MINUTES": int(os.getenv("ACCESS_TOKEN_MINUTES", "30")),
        "REFRESH_TOKEN_DAYS": int(os.getenv("REFRESH_TOKEN_DAYS", "7")),
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "SESSION_COOKIE_SECURE": _bool("SESSION_COOKIE_SECURE", production),
        "PERMANENT_SESSION_LIFETIME": 8 * 3600,
        "ALLOW_REGISTRATION": _bool("ALLOW_REGISTRATION", True),
        "RATELIMIT_ENABLED": _bool("RATELIMIT_ENABLED", True),
        "RATELIMIT_STORAGE_URI": os.getenv("RATELIMIT_STORAGE_URI", "memory://"),
        "AUTH_RATE_LIMIT": os.getenv("AUTH_RATE_LIMIT", "10 per minute"),
        "TRUSTED_PROXIES": int(os.getenv("TRUSTED_PROXIES", "0")),
        "MAX_ATTACHMENT_BYTES": int(os.getenv("MAX_ATTACHMENT_BYTES", str(2 * 1024 * 1024))),
        "METRICS_TOKEN": os.getenv("METRICS_TOKEN", ""),
        "LOG_LEVEL": os.getenv("LOG_LEVEL", "INFO"),
        # ML triage. Thresholds come from docs/EVALUATION.md.
        "EMBEDDING_PROVIDER": provider,
        "CLASSIFIER_FEATURES": os.getenv(
            "CLASSIFIER_FEATURES", "minilm" if provider == "minilm" else "tfidf"
        ),
        "MINILM_DIR": os.getenv("MINILM_DIR", "models/minilm"),
        "TRIAGE_MODEL_PATH": os.getenv("TRIAGE_MODEL_PATH", "models/triage.joblib"),
        "CATEGORY_THRESHOLD": float(os.getenv("CATEGORY_THRESHOLD", "0.5")),
        "AUTO_APPLY_SEVERITY": _bool("AUTO_APPLY_SEVERITY", False),
        "SEVERITY_THRESHOLD": float(os.getenv("SEVERITY_THRESHOLD", "0.6")),
        "CRITICAL_FLAG_PROBABILITY": float(os.getenv("CRITICAL_FLAG_PROBABILITY", "0.25")),
        "DUPLICATE_THRESHOLD": float(os.getenv("DUPLICATE_THRESHOLD", "0.35")),
    }
    config.update(overrides or {})
    config["MAX_CONTENT_LENGTH"] = config["MAX_ATTACHMENT_BYTES"] + 256 * 1024
    return config
