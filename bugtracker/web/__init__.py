"""Server-rendered UI. Uses a session cookie, so every POST carries a CSRF token."""

from flask import Blueprint

web = Blueprint("web", __name__)

from bugtracker.web import views  # noqa: E402,F401  (registers the routes)
