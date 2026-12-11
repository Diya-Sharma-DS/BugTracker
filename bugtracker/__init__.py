"""Application factory for the Bug Tracker modular monolith."""

from flask import Flask
from werkzeug.middleware.proxy_fix import ProxyFix

from bugtracker.api import api
from bugtracker.cli import register_cli
from bugtracker.config import load_config
from bugtracker.errors import register_error_handlers
from bugtracker.extensions import csrf, db, limiter, migrate
from bugtracker.observability import init_observability
from bugtracker.services.triage import TriageEngine
from bugtracker.web import web


def create_app(overrides: dict | None = None) -> Flask:
    app = Flask(__name__, template_folder="web/templates", static_folder="web/static")
    app.config.update(load_config(overrides))
    if app.config["TRUSTED_PROXIES"]:
        hops = app.config["TRUSTED_PROXIES"]
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=hops, x_proto=hops, x_host=hops)

    db.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)
    limiter.init_app(app)
    app.extensions["triage"] = TriageEngine(app.config)

    init_observability(app)
    register_error_handlers(app)
    app.register_blueprint(api, url_prefix="/api/v1")
    csrf.exempt(api)  # the API accepts Bearer tokens only, never cookies
    app.register_blueprint(web)
    register_cli(app)

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; "
            "form-action 'self'; base-uri 'none'",
        )
        if not response.cache_control.max_age and "text/html" in response.content_type:
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    return app
