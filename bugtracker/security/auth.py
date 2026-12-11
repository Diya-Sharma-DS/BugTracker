from functools import wraps

from flask import g, request

from bugtracker.errors import Forbidden, Unauthorized
from bugtracker.extensions import db
from bugtracker.models import User
from bugtracker.security.tokens import read_token


def user_for_claims(claims: dict) -> User:
    """The role is read from the database, so demotion takes effect immediately."""
    user = db.session.get(User, int(claims["sub"]))
    if user is None or not user.is_active or user.token_version != claims["ver"]:
        raise Unauthorized("This login is no longer valid")
    return user


def require_auth(*roles: str):
    """Protect an API view. Bearer tokens only, so no cookie means no CSRF."""

    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            scheme, _, token = request.headers.get("Authorization", "").partition(" ")
            if scheme.lower() != "bearer" or not token:
                raise Unauthorized("Authentication required")
            g.user = user_for_claims(read_token(token, "access"))
            if roles and g.user.role not in roles:
                raise Forbidden("Your role does not allow this")
            return view(*args, **kwargs)

        return wrapper

    return decorator
