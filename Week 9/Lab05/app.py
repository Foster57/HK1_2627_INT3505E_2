import re
from flask import Flask, jsonify, request

app = Flask(__name__)

SUPPORTED_VERSIONS = {"1", "2"}
DEFAULT_VERSION = "2"
VENDOR_RE = re.compile(r"application/vnd\.acme\.user\.v(\d+)\+json")

# Simulated dual persistence stores (Page 19: Dual-write & Read-then-write)
V1_STORE = {
    1: {"id": 1, "full_name": "Văn Nguyễn", "email": "a@vnu.vn"},
    2: {"id": 2, "full_name": "Trang Trần", "email": "b@vnu.vn"},  # v1-only cold record
}
V2_STORE = {
    1: {"id": 1, "first_name": "Văn", "last_name": "Nguyễn", "email": "a@vnu.vn"},
}
_NEXT_ID = 3


def _resolve_version() -> tuple[str | None, str]:
    """Resolve version from Accept media-type or query string (?version= / ?v=)."""
    accept = request.headers.get("Accept", "")
    match = VENDOR_RE.search(accept)
    if match:
        ver = match.group(1)
        if ver not in SUPPORTED_VERSIONS:
            return None, "media-type"
        return ver, "media-type"

    if "application/vnd.acme." in accept:
        return None, "media-type"

    q_ver = request.args.get("version") or request.args.get("v")
    if q_ver is not None:
        if q_ver not in SUPPORTED_VERSIONS:
            return None, "query"
        return q_ver, "query"

    return DEFAULT_VERSION, "default"


def _read_v2_with_lazy_migration(uid: int) -> dict | None:
    """Read from v2 store; on miss, read v1 and lazily migrate (Read-then-write)."""
    record = V2_STORE.get(uid)
    if record is not None:
        return record

    legacy = V1_STORE.get(uid)
    if legacy is None:
        return None

    parts = legacy["full_name"].split(" ", 1)
    first_name = parts[0]
    last_name = parts[1] if len(parts) > 1 else ""
    migrated = {
        "id": uid,
        "first_name": first_name,
        "last_name": last_name,
        "email": legacy["email"],
    }
    V2_STORE[uid] = migrated
    return migrated


def _format_response(payload: dict, version: str, via: str, status: int = 200):
    resp = jsonify(payload)
    resp.status_code = status
    resp.headers["X-API-Version-Served"] = version
    resp.headers["X-Version-Source"] = via
    resp.headers["Vary"] = "Accept"
    if via == "media-type":
        resp.headers["Content-Type"] = f"application/vnd.acme.user.v{version}+json"
    return resp


@app.route("/users/<int:uid>", methods=["GET"])
def get_user(uid: int):
    version, via = _resolve_version()
    if version is None:
        code = 406 if via == "media-type" else 400
        return jsonify({"error": "unsupported version"}), code

    if version == "1":
        u = V1_STORE.get(uid)
        if not u:
            return _format_response({"error": "not found"}, version, via, 404)
        return _format_response(u, version, via, 200)

    u = _read_v2_with_lazy_migration(uid)
    if not u:
        return _format_response({"error": "not found"}, version, via, 404)
    return _format_response(u, version, via, 200)


@app.route("/users", methods=["POST"])
def create_user():
    global _NEXT_ID
    version, via = _resolve_version()
    if version is None:
        code = 406 if via == "media-type" else 400
        return jsonify({"error": "unsupported version"}), code

    data = request.get_json(silent=True) or {}
    uid = _NEXT_ID
    _NEXT_ID += 1

    if version == "1":
        full_name = data.get("full_name", "").strip()
        parts = full_name.split(" ", 1)
        first_name = parts[0] if parts else ""
        last_name = parts[1] if len(parts) > 1 else ""
    else:
        first_name = data.get("first_name", "").strip()
        last_name = data.get("last_name", "").strip()
        full_name = f"{first_name} {last_name}".strip()

    email = data.get("email", "")

    # Dual-write to both v1 and v2 stores
    v1_record = {"id": uid, "full_name": full_name, "email": email}
    v2_record = {
        "id": uid,
        "first_name": first_name,
        "last_name": last_name,
        "email": email,
    }
    V1_STORE[uid] = v1_record
    V2_STORE[uid] = v2_record

    payload = v1_record if version == "1" else v2_record
    return _format_response(payload, version, via, 201)


if __name__ == "__main__":
    app.run(debug=True, port=5000)
