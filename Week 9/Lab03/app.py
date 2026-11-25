from datetime import datetime, timezone
import logging

from flask import Flask
from sunset import deprecate_at

logging.basicConfig(level=logging.INFO)

app = Flask(__name__)

USERS = {
    1: {"first_name": "Văn A", "last_name": "Nguyễn", "email": "a@vnu.vn"},
    2: {"first_name": "Trang", "last_name": "Trần", "email": "b@vnu.vn"},
}

V0_SUNSET = datetime(2024, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
V1_SUNSET = datetime(2026, 12, 31, 23, 59, 59, tzinfo=timezone.utc)


@app.route("/api/v0/users/<int:uid>")
@deprecate_at(V0_SUNSET, replacement="/api/v2/users")
def get_v0(uid):
    u = USERS.get(uid)
    if not u:
        return {"error": "not found"}, 404
    return {"id": uid, "name": u["first_name"]}


@app.route("/api/v1/users/<int:uid>")
@deprecate_at(V1_SUNSET, replacement="/api/v2/users")
def get_v1(uid):
    u = USERS.get(uid)
    if not u:
        return {"error": "not found"}, 404
    return {"id": uid, "full_name": f"{u['last_name']} {u['first_name']}"}


@app.route("/api/v2/users/<int:uid>")
def get_v2(uid):
    u = USERS.get(uid)
    if not u:
        return {"error": "not found"}, 404
    return {
        "id": uid,
        "first_name": u["first_name"],
        "last_name": u["last_name"],
        "email": u["email"],
    }


if __name__ == "__main__":
    app.run(debug=True, port=5000)
