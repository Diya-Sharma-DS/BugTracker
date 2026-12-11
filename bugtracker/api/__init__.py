"""REST API, version 1."""

from flask import Blueprint

api = Blueprint("api", __name__)

from bugtracker.api import auth, issues, users  # noqa: E402,F401  (registers the routes)
