from flask import current_app, g, jsonify

from bugtracker.api import api, serializers
from bugtracker.api.helpers import body
from bugtracker.errors import Forbidden
from bugtracker.extensions import limiter
from bugtracker.schemas import LoginIn, RefreshIn, RegisterIn
from bugtracker.security.auth import require_auth, user_for_claims
from bugtracker.security.tokens import issue_token, read_token
from bugtracker.services import users

auth_limit = limiter.shared_limit(lambda: current_app.config["AUTH_RATE_LIMIT"], scope="auth")


def _tokens(user):
    return jsonify(
        access_token=issue_token(user, "access"),
        refresh_token=issue_token(user, "refresh"),
        token_type="Bearer",  # noqa: S106 - a scheme name, not a secret
        expires_in=current_app.config["ACCESS_TOKEN_MINUTES"] * 60,
    )


@api.post("/auth/register")
@auth_limit
def register():
    if not current_app.config["ALLOW_REGISTRATION"]:
        raise Forbidden("Registration is disabled")
    data = body(RegisterIn)  # has no role field: new accounts are always reporters
    user = users.create_user(data.username, data.email, data.password)
    return jsonify(serializers.user_full(user)), 201


@api.post("/auth/login")
@auth_limit
def login():
    data = body(LoginIn)
    return _tokens(users.authenticate(data.username, data.password))


@api.post("/auth/refresh")
@auth_limit
def refresh():
    claims = read_token(body(RefreshIn).refresh_token, "refresh")
    return _tokens(user_for_claims(claims))


@api.post("/auth/logout")
@require_auth()
def logout():
    """Revokes every access and refresh token of this user."""
    users.revoke_logins(g.user)
    return "", 204


@api.get("/auth/me")
@require_auth()
def me():
    return jsonify(serializers.user_full(g.user))
