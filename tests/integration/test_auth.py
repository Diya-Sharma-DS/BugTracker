from datetime import timedelta

import jwt

from bugtracker.extensions import limiter
from bugtracker.models import utcnow
from tests.conftest import PASSWORD

NEW = {"username": "newbie", "email": "new@example.com", "password": PASSWORD}


def test_register_creates_a_reporter_and_hides_the_hash(client):
    response = client.post("/api/v1/auth/register", json=NEW)
    assert response.status_code == 201
    assert response.json["role"] == "reporter"
    assert "password" not in str(response.json)


def test_cannot_register_as_admin(client):
    response = client.post("/api/v1/auth/register", json=NEW | {"role": "admin"})
    assert response.status_code == 422


def test_duplicate_registration(client):
    client.post("/api/v1/auth/register", json=NEW)
    again = client.post("/api/v1/auth/register", json=NEW | {"username": "NEWBIE"})
    assert again.status_code == 409


def test_wrong_password_and_unknown_user_look_the_same(client, accounts):
    wrong = client.post("/api/v1/auth/login", json={"username": "dev", "password": "nope"})
    unknown = client.post("/api/v1/auth/login", json={"username": "ghost", "password": "nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json["error"]["message"] == unknown.json["error"]["message"]


def test_refresh_and_logout_revokes_everything(client, accounts):
    tokens = client.post(
        "/api/v1/auth/login", json={"username": "dev", "password": PASSWORD}
    ).json
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    refresh = {"refresh_token": tokens["refresh_token"]}
    assert client.post("/api/v1/auth/refresh", json=refresh).status_code == 200
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    assert client.post("/api/v1/auth/refresh", json=refresh).status_code == 401


def test_bad_tokens_are_rejected(app, client, accounts):
    claims = {"sub": str(accounts["admin"]), "type": "access", "ver": 0}
    claims["exp"] = utcnow() + timedelta(minutes=5)
    forged = jwt.encode(claims, "attacker-key-" * 4, algorithm="HS256")
    unsigned = jwt.encode(claims, None, algorithm="none")
    expired = jwt.encode(claims | {"exp": utcnow() - timedelta(1)}, app.config["JWT_SECRET"])
    refresh_as_access = jwt.encode(claims | {"type": "refresh"}, app.config["JWT_SECRET"])
    for token in (forged, unsigned, expired, refresh_as_access, "junk"):
        response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"


def test_login_is_rate_limited(app, client, accounts, monkeypatch):
    monkeypatch.setattr(limiter, "enabled", True)
    monkeypatch.setitem(app.config, "AUTH_RATE_LIMIT", "3 per minute")
    limiter.reset()
    codes = [
        client.post("/api/v1/auth/login", json={"username": "dev", "password": "x"}).status_code
        for _ in range(5)
    ]
    limiter.reset()
    assert codes == [401, 401, 401, 429, 429]
