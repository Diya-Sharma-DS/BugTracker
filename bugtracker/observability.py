"""JSON logs, request ids, Prometheus metrics and health checks."""

import json
import logging
import re
import secrets
import sys
import time

from flask import Flask, Response, current_app, g, jsonify, request
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from sqlalchemy import text

from bugtracker.extensions import db, limiter

REQUESTS = Counter("http_requests_total", "HTTP requests", ["method", "endpoint", "status"])
LATENCY = Histogram("http_request_duration_seconds", "Request latency", ["endpoint"])
PREDICTIONS = Counter("triage_predictions_total", "Predictions made", ["outcome"])
REVIEWS = Counter("triage_reviews_total", "Human reviews of predictions", ["action"])
TRIAGE_FAILURES = Counter("triage_failures_total", "Triage runs that raised")
TRIAGE_SECONDS = Histogram("triage_duration_seconds", "Time spent on triage")
DUPLICATE_SUGGESTIONS = Counter("duplicate_suggestions_total", "Duplicates suggested")
LOGIN_FAILURES = Counter("login_failures_total", "Rejected logins")

_STANDARD = set(vars(logging.makeLogRecord({}))) | {"message", "asctime"}
_REQUEST_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")
log = logging.getLogger("bugtracker.request")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        entry |= {k: v for k, v in vars(record).items() if k not in _STANDARD}
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


def init_observability(app: Flask) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("bugtracker")
    logger.handlers = [handler]
    logger.setLevel(app.config["LOG_LEVEL"])
    logger.propagate = app.config["TESTING"]

    @app.before_request
    def start():
        supplied = request.headers.get("X-Request-ID", "")
        g.request_id = supplied if _REQUEST_ID.match(supplied) else secrets.token_hex(12)
        g.started = time.perf_counter()

    @app.after_request
    def finish(response):
        # Label by route name, never by raw path, to keep metric cardinality bounded.
        endpoint = request.endpoint or "unmatched"
        elapsed = time.perf_counter() - g.get("started", time.perf_counter())
        REQUESTS.labels(request.method, endpoint, response.status_code).inc()
        LATENCY.labels(endpoint).observe(elapsed)
        response.headers["X-Request-ID"] = g.get("request_id", "")
        if not (request.path.startswith("/health") or request.path == "/metrics"):
            log.info(
                "request",
                extra={
                    "request_id": g.get("request_id"),
                    "method": request.method,
                    "path": request.path,  # no query string: it can hold search text
                    "status": response.status_code,
                    "duration_ms": round(elapsed * 1000, 1),
                    "user_id": getattr(g.get("user"), "id", None),
                },
            )
        return response

    @app.get("/health/live")
    @limiter.exempt
    def live():
        return jsonify(status="ok")

    @app.get("/health/ready")
    @limiter.exempt
    def ready():
        try:
            revision = db.session.scalar(text("SELECT version_num FROM alembic_version"))
            database = {"status": "ok", "revision": revision}
        except Exception:
            db.session.rollback()
            log.exception("database_not_ready")
            database = {"status": "unavailable"}
        # Triage is optional: the tracker still works without it.
        triage = current_app.extensions["triage"].status()
        ok = database["status"] == "ok"
        return (
            jsonify(status="ok" if ok else "unavailable", database=database, triage=triage),
            200 if ok else 503,
        )

    @app.get("/metrics")
    @limiter.exempt
    def metrics():
        token = current_app.config["METRICS_TOKEN"]
        supplied = request.headers.get("Authorization", "")
        if token and not secrets.compare_digest(supplied.encode(), f"Bearer {token}".encode()):
            return Response("Unauthorized\n", 401)
        return Response(generate_latest(), content_type=CONTENT_TYPE_LATEST)
