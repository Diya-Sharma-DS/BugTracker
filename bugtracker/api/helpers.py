from flask import request

from bugtracker.errors import AppError


def body(schema):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        error = AppError("Send a JSON object with Content-Type: application/json")
        error.status = 400 if request.is_json else 415
        error.code = "bad_request" if request.is_json else "unsupported_media_type"
        raise error
    return schema.model_validate(data)
