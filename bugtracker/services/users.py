from sqlalchemy import func, or_, select
from werkzeug.security import check_password_hash, generate_password_hash

from bugtracker import observability as obs
from bugtracker.errors import Conflict, NotFound, Unauthorized
from bugtracker.extensions import db
from bugtracker.models import User

# Checked when the username is unknown, so both failures take the same time.
_DUMMY_HASH = generate_password_hash("not-a-real-password")


def create_user(username: str, email: str, password: str, role: str = "reporter") -> User:
    username, email = username.strip(), email.strip().lower()
    taken = db.session.scalar(
        select(User.id).where(
            or_(func.lower(User.username) == username.lower(), User.email == email)
        )
    )
    if taken:
        raise Conflict("That username or email is already registered")
    user = User(
        username=username,
        email=email,
        password_hash=generate_password_hash(password),
        role=role,
    )
    db.session.add(user)
    db.session.commit()
    return user


def authenticate(identifier: str, password: str) -> User:
    identifier = identifier.strip().lower()
    user = db.session.scalar(
        select(User).where(
            or_(func.lower(User.username) == identifier, User.email == identifier)
        )
    )
    valid = check_password_hash(user.password_hash if user else _DUMMY_HASH, password)
    if not (user and valid and user.is_active):
        obs.LOGIN_FAILURES.inc()
        raise Unauthorized("Wrong username or password")
    return user


def revoke_logins(user: User) -> None:
    user.token_version += 1
    db.session.commit()


def list_users() -> list[User]:
    return list(db.session.scalars(select(User).order_by(User.id)))


def assignable_users() -> list[User]:
    return list(
        db.session.scalars(
            select(User)
            .where(User.role.in_(("developer", "admin")), User.is_active)
            .order_by(User.username)
        )
    )


def update_user(user_id: int, role: str | None, is_active: bool | None) -> User:
    user = db.session.get(User, user_id)
    if user is None:
        raise NotFound("User not found")
    losing_admin = user.role == "admin" and (
        (role is not None and role != "admin") or is_active is False
    )
    if losing_admin:
        # Lock the admin rows so two requests cannot demote each other at once.
        admins = db.session.scalars(
            select(User.id).where(User.role == "admin", User.is_active).with_for_update()
        ).all()
        if admins == [user.id]:
            raise Conflict("The last active administrator cannot be removed")
    if role is not None:
        user.role = role
    if is_active is not None:
        user.is_active = is_active
        if not is_active:
            user.token_version += 1
    db.session.commit()
    return user
