from flask import jsonify

from bugtracker.api import api, serializers
from bugtracker.api.helpers import body
from bugtracker.schemas import UserUpdate
from bugtracker.security.auth import require_auth
from bugtracker.services import users


@api.get("/users")
@require_auth("admin")
def list_users():
    return jsonify(items=[serializers.user_full(u) for u in users.list_users()])


@api.get("/users/assignees")
@require_auth("developer", "admin")
def assignees():
    return jsonify(items=[serializers.user_ref(u) for u in users.assignable_users()])


@api.patch("/users/<int:user_id>")
@require_auth("admin")
def update_user(user_id):
    data = body(UserUpdate)
    return jsonify(serializers.user_full(users.update_user(user_id, data.role, data.is_active)))
