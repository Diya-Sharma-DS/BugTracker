"""One exception hierarchy, rendered consistently as JSON (API) or HTML (web)."""

import logging

from flask import Flask, g, jsonify, render_template, request
from flask_wtf.csrf import CSRFError
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from werkzeug.exceptions import HTTPException

from bugtracker.extensions import db

log = logging.getLogger(__name__)


class AppError(Exception):
    status = 400
    code = "bad_request"

    def __init__(self, message: str, details: list | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details


class Unauthorized(AppError):
    status, code = 401, "unauthorized"


class Forbidden(AppError):
    status, code = 403, "forbidden"


class NotFound(AppError):
    status, code = 404, "not_found"


class Conflict(AppError):
    status, code = 409, "conflict"


class Invalid(AppError):
    status, code = 422, "validation_error"


def validation_details(error: ValidationError) -> list[dict]:
    # Only the location and message: never echo input back (it may contain a password).
    return [
        {"field": ".".join(str(p) for p in item["loc"]), "message": item["msg"]}
        for item in error.errors()
    ]


def wants_json() -> bool:
    return request.path.startswith(("/api/", "/health", "/metrics"))


def _respond(status: int, code: str, message: str, details: list | None = None):
    if wants_json():
        body = {"code": code, "message": message, "request_id": g.get("request_id")}
        if details:
            body["details"] = details
        response = jsonify(error=body)
        if status == 401:
            response.headers["WWW-Authenticate"] = "Bearer"
        return response, status
    return (
        render_template("error.html", status=status, message=message, details=details),
        status,
    )


def register_error_handlers(app: Flask) -> None:
    @app.errorhandler(AppError)
    def app_error(error: AppError):
        db.session.rollback()
        return _respond(error.status, error.code, error.message, error.details)

    @app.errorhandler(ValidationError)
    def invalid(error: ValidationError):
        return _respond(422, "validation_error", "Invalid input", validation_details(error))

    @app.errorhandler(IntegrityError)
    def integrity(_error: IntegrityError):
        db.session.rollback()
        return _respond(409, "conflict", "The change conflicts with existing data")

    @app.errorhandler(CSRFError)
    def csrf_error(_error: CSRFError):
        return _respond(400, "csrf_failed", "The form expired. Reload the page and try again.")

    @app.errorhandler(HTTPException)
    def http_error(error: HTTPException):
        code = error.name.lower().replace(" ", "_")
        response = _respond(error.code, code, error.description)
        if error.code == 405 and getattr(error, "valid_methods", None):
            response[0].headers["Allow"] = ", ".join(error.valid_methods)
        return response

    @app.errorhandler(Exception)
    def unexpected(error: Exception):
        db.session.rollback()
        log.error("unhandled_exception", exc_info=error)
        return _respond(500, "internal_error", "Something went wrong")
