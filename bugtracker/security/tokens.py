import secrets
from datetime import timedelta

import jwt
from flask import current_app

from bugtracker.errors import Unauthorized
from bugtracker.models import User, utcnow


def issue_token(user: User, kind: str) -> str:
    lifetime = (
        timedelta(minutes=current_app.config["ACCESS_TOKEN_MINUTES"])
        if kind == "access"
        else timedelta(days=current_app.config["REFRESH_TOKEN_DAYS"])
    )
    now = utcnow()
    claims = {
        "sub": str(user.id),
        "type": kind,
        "ver": user.token_version,
        "iat": now,
        "exp": now + lifetime,
        "jti": secrets.token_hex(8),
    }
    return jwt.encode(claims, current_app.config["JWT_SECRET"], algorithm="HS256")


def read_token(token: str, kind: str) -> dict:
    try:
        claims = jwt.decode(
            token,
            current_app.config["JWT_SECRET"],
            algorithms=["HS256"],  # fixed: the token's own header is never trusted
            options={"require": ["sub", "type", "ver", "exp"]},
        )
    except jwt.ExpiredSignatureError:
        raise Unauthorized("Token has expired") from None
    except jwt.InvalidTokenError:
        raise Unauthorized("Invalid token") from None
    if claims["type"] != kind:
        raise Unauthorized(f"An {kind} token is required")
    return claims
