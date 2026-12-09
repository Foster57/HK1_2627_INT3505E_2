import hashlib
import os
import re
import secrets
import sqlite3
import time
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path

import click
import jwt
from flask import Flask, current_app, g, jsonify, request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_talisman import Talisman
from werkzeug.security import check_password_hash, generate_password_hash

JWT_ISSUER = "https://api.example.com"
JWT_AUDIENCE = "social-network-api"
ACCESS_TOKEN_TTL = 15 * 60
REFRESH_TOKEN_TTL = 7 * 24 * 60 * 60
DEFAULT_SCOPES = "posts:read posts:write"

POSITIVE_ID_RE = re.compile(r"^[1-9][0-9]{0,17}$")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def problem(status: int, code: str, title: str, detail: str | None = None):
    payload = {
        "title": title,
        "status": status,
        "code": code,
    }
    if detail:
        payload["detail"] = detail
    response = jsonify(payload)
    response.status_code = status
    response.headers["Content-Type"] = "application/problem+json"
    return response


def get_db() -> sqlite3.Connection:
    if "db_conn" not in g:
        conn = sqlite3.connect(current_app.config["DATABASE_PATH"])
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        g.db_conn = conn
    return g.db_conn


def hash_refresh_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def is_valid_utf8_str(value, min_len: int = 1, max_len: int = 255) -> bool:
    if not isinstance(value, str) or not (min_len <= len(value) <= max_len):
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def resolve_authenticated_user():
    if "auth_checked" in g:
        return g.auth_user

    g.auth_checked = True
    g.auth_user = None
    g.auth_scopes = set()

    auth_header = request.headers.get("Authorization", "")
    scheme, _, raw_token = auth_header.partition(" ")
    if scheme.lower() != "bearer" or not (1 <= len(raw_token) <= 2048):
        return None

    try:
        claims = jwt.decode(
            raw_token,
            current_app.config["JWT_SECRET"],
            algorithms=["HS256"],
            issuer=JWT_ISSUER,
            audience=JWT_AUDIENCE,
            options={
                "require": ["sub", "iss", "aud", "iat", "exp", "token_use", "scope"]
            },
        )
    except jwt.InvalidTokenError:
        return None

    sub = claims.get("sub")
    scope_claim = claims.get("scope")
    if (
        claims.get("token_use") != "access"
        or not isinstance(sub, str)
        or not POSITIVE_ID_RE.fullmatch(sub)
        or not isinstance(scope_claim, str)
    ):
        return None

    user_row = (
        get_db()
        .execute("SELECT id, email, role FROM users WHERE id = ?", (int(sub),))
        .fetchone()
    )
    if user_row is None:
        return None

    g.auth_user = user_row
    g.auth_scopes = set(scope_claim.split())
    return g.auth_user


def require_scope(required_scope: str):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = resolve_authenticated_user()
            if user is None:
                resp = problem(
                    401,
                    "UNAUTHORIZED",
                    "Authentication required",
                    "Missing, expired, or invalid Bearer access token.",
                )
                resp.headers["WWW-Authenticate"] = 'Bearer realm="social-network-api"'
                return resp

            if required_scope not in g.auth_scopes:
                resp = problem(
                    403,
                    "INSUFFICIENT_SCOPE",
                    "Insufficient token scope",
                    f"Required scope: {required_scope}",
                )
                resp.headers["WWW-Authenticate"] = (
                    f'Bearer error="insufficient_scope", scope="{required_scope}"'
                )
                return resp

            return fn(*args, **kwargs)

        return wrapper

    return decorator


def rate_limit_key() -> str:
    user = resolve_authenticated_user()
    if user is not None:
        return f"user:{user['id']}"
    return f"ip:{get_remote_address()}"


def issue_token_pair(
    db: sqlite3.Connection, user_row, family_id: str, refresh_exp: int, now_ts: int
) -> dict:
    raw_refresh = secrets.token_urlsafe(32)
    db.execute(
        "INSERT INTO refresh_tokens (token_hash, family_id, user_id, expires_at, is_used) "
        "VALUES (?, ?, ?, ?, 0)",
        (hash_refresh_token(raw_refresh), family_id, user_row["id"], refresh_exp),
    )

    access_jwt = jwt.encode(
        {
            "sub": str(user_row["id"]),
            "iss": JWT_ISSUER,
            "aud": JWT_AUDIENCE,
            "iat": now_ts,
            "exp": now_ts + ACCESS_TOKEN_TTL,
            "jti": secrets.token_hex(16),
            "token_use": "access",
            "scope": DEFAULT_SCOPES,
        },
        current_app.config["JWT_SECRET"],
        algorithm="HS256",
    )

    return {
        "access_token": access_jwt,
        "refresh_token": raw_refresh,
        "token_type": "Bearer",
        "expires_in": ACCESS_TOKEN_TTL,
        "refresh_expires_in": refresh_exp - now_ts,
        "scope": DEFAULT_SCOPES,
        "user": {
            "id": user_row["id"],
            "roles": [user_row["role"]],
        },
    }


def validate_post_payload(partial: bool = False) -> dict | None:
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not payload:
        return None
    allowed_fields = {"content", "visibility"}
    if set(payload.keys()) - allowed_fields:
        return None
    if not partial and "content" not in payload:
        return None
    if "content" in payload:
        content = payload["content"]
        if not is_valid_utf8_str(content, 1, 5000) or not content.strip():
            return None
    if "visibility" in payload and payload["visibility"] not in ("public", "private"):
        return None
    return payload


def create_app() -> Flask:
    jwt_secret = os.environ.get("JWT_SECRET", "")
    if len(jwt_secret.encode("utf-8")) < 32:
        raise RuntimeError(
            "JWT_SECRET environment variable is required and must be at least 32 bytes."
        )

    app = Flask(__name__)
    default_db_path = Path(app.instance_path) / "social.sqlite3"
    db_path = Path(os.environ.get("BAI2_DATABASE_PATH") or default_db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    trusted_hosts_env = os.environ.get("BAI2_TRUSTED_HOSTS", "127.0.0.1,localhost")
    trusted_hosts = [h.strip() for h in trusted_hosts_env.split(",") if h.strip()]

    app.config.update(
        JWT_SECRET=jwt_secret,
        DATABASE_PATH=db_path,
        MAX_CONTENT_LENGTH=64 * 1024,
        TRUSTED_HOSTS=trusted_hosts,
    )

    @app.teardown_appcontext
    def close_db_connection(_exc):
        conn = g.pop("db_conn", None)
        if conn is not None:
            conn.close()

    with app.app_context():
        schema_sql = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
        get_db().executescript(schema_sql)

    @app.before_request
    def ignore_untrusted_forwarded_proto():
        # Strip X-Forwarded-Proto when running directly without a verified reverse proxy
        request.environ.pop("HTTP_X_FORWARDED_PROTO", None)

    Talisman(
        app,
        force_https=True,
        content_security_policy={
            "default-src": "'none'",
            "frame-ancestors": "'none'",
        },
        referrer_policy="no-referrer",
    )

    limiter = Limiter(
        key_func=rate_limit_key,
        app=app,
        headers_enabled=True,
        default_limits=["60/minute"],
        storage_uri=os.environ.get("RATELIMIT_STORAGE_URI", "memory://"),
    )

    # Pre-computed dummy hash prevents timing oracle on unknown emails during login
    dummy_pw_hash = generate_password_hash(secrets.token_hex(32))

    @app.after_request
    def apply_no_store_cache(response):
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(413)
    def handle_payload_too_large(_exc):
        return problem(413, "PAYLOAD_TOO_LARGE", "Request body exceeds maximum allowed size")

    @app.errorhandler(429)
    def handle_rate_limit(_exc):
        return problem(429, "TOO_MANY_REQUESTS", "Rate limit exceeded")

    @app.cli.command("create-user")
    @click.argument("email")
    @click.password_option()
    @click.option("--admin", is_flag=True, help="Grant admin role")
    def create_user_cmd(email: str, password: str, admin: bool):
        normalized_email = email.strip().lower()
        if (
            not is_valid_utf8_str(normalized_email, 3, 254)
            or "@" not in normalized_email
            or not is_valid_utf8_str(password, 12, 128)
        ):
            raise click.ClickException(
                "Valid email and password (12-128 characters) are required."
            )
        db = get_db()
        try:
            with db:
                db.execute(
                    "INSERT INTO users (email, password_hash, role, created_at) VALUES (?, ?, ?, ?)",
                    (
                        normalized_email,
                        generate_password_hash(password),
                        "admin" if admin else "user",
                        utc_now_iso(),
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise click.ClickException("Email is already registered.") from exc
        click.echo(f"Created {'admin' if admin else 'user'}: {normalized_email}")

    @app.post("/auth/login")
    @limiter.limit("5/minute", key_func=get_remote_address)
    def login():
        if not request.is_json:
            return problem(415, "UNSUPPORTED_MEDIA_TYPE", "Content-Type must be application/json")
        body = request.get_json(silent=True)
        if (
            not isinstance(body, dict)
            or set(body.keys()) != {"email", "password"}
            or not is_valid_utf8_str(body["email"], 3, 254)
            or not is_valid_utf8_str(body["password"], 1, 128)
        ):
            return problem(400, "INVALID_REQUEST", "Email and password strings are required")

        db = get_db()
        user_row = db.execute(
            "SELECT * FROM users WHERE email = ?",
            (body["email"].strip().lower(),),
        ).fetchone()

        target_hash = user_row["password_hash"] if user_row is not None else dummy_pw_hash
        if not check_password_hash(target_hash, body["password"]) or user_row is None:
            return problem(401, "INVALID_CREDENTIALS", "Invalid credentials")

        now_ts = int(time.time())
        with db:
            db.execute("DELETE FROM refresh_tokens WHERE expires_at <= ?", (now_ts,))
            tokens = issue_token_pair(
                db,
                user_row,
                family_id=secrets.token_hex(16),
                refresh_exp=now_ts + REFRESH_TOKEN_TTL,
                now_ts=now_ts,
            )
        return jsonify(tokens), 200

    @app.post("/auth/refresh")
    @limiter.limit("10/minute", key_func=get_remote_address)
    def refresh():
        if not request.is_json:
            return problem(415, "UNSUPPORTED_MEDIA_TYPE", "Content-Type must be application/json")
        body = request.get_json(silent=True)
        if (
            not isinstance(body, dict)
            or set(body.keys()) != {"refresh_token"}
            or not is_valid_utf8_str(body["refresh_token"], 16, 256)
        ):
            return problem(400, "INVALID_REQUEST", "Valid refresh_token string is required")

        hashed = hash_refresh_token(body["refresh_token"])
        db = get_db()
        with db:
            db.execute("BEGIN IMMEDIATE")
            now_ts = int(time.time())
            record = db.execute(
                "SELECT * FROM refresh_tokens WHERE token_hash = ? AND expires_at > ?",
                (hashed, now_ts),
            ).fetchone()
            if record is None:
                return problem(401, "REFRESH_TOKEN_INVALID", "Invalid or expired refresh token")

            if record["is_used"]:
                # Reuse detected: revoke the entire refresh token family immediately
                db.execute(
                    "DELETE FROM refresh_tokens WHERE family_id = ?",
                    (record["family_id"],),
                )
                return problem(
                    401,
                    "REFRESH_TOKEN_REUSED",
                    "Refresh token reuse detected; session revoked",
                )

            user_row = db.execute(
                "SELECT id, role FROM users WHERE id = ?",
                (record["user_id"],),
            ).fetchone()
            if user_row is None:
                return problem(401, "REFRESH_TOKEN_INVALID", "User no longer exists")

            db.execute(
                "UPDATE refresh_tokens SET is_used = 1 WHERE token_hash = ?",
                (hashed,),
            )
            tokens = issue_token_pair(
                db,
                user_row,
                family_id=record["family_id"],
                refresh_exp=record["expires_at"],
                now_ts=now_ts,
            )
        return jsonify(tokens), 200

    @app.post("/posts")
    @limiter.limit("10/minute")
    @require_scope("posts:write")
    def create_post():
        if not request.is_json:
            return problem(415, "UNSUPPORTED_MEDIA_TYPE", "Content-Type must be application/json")
        payload = validate_post_payload(partial=False)
        if payload is None:
            return problem(400, "INVALID_POST", "Invalid post content or visibility")

        now_iso = utc_now_iso()
        db = get_db()
        with db:
            row = db.execute(
                "INSERT INTO posts (author_id, content, visibility, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?) RETURNING *",
                (
                    g.auth_user["id"],
                    payload["content"],
                    payload.get("visibility", "public"),
                    now_iso,
                    now_iso,
                ),
            ).fetchone()
        return jsonify(dict(row)), 201, {"Location": f"/posts/{row['id']}"}

    @app.get("/posts/<post_id>")
    @require_scope("posts:read")
    def get_post(post_id: str):
        if not POSITIVE_ID_RE.fullmatch(post_id):
            return problem(400, "INVALID_POST_ID", "Post ID must be a positive integer")

        row = (
            get_db()
            .execute("SELECT * FROM posts WHERE id = ?", (int(post_id),))
            .fetchone()
        )
        if row is None:
            return problem(404, "POST_NOT_FOUND", "Post not found")

        if (
            row["visibility"] == "private"
            and row["author_id"] != g.auth_user["id"]
            and g.auth_user["role"] != "admin"
        ):
            return problem(403, "FORBIDDEN", "You do not have permission to view this post")

        return jsonify(dict(row)), 200

    @app.route("/posts/<post_id>", methods=["PATCH", "DELETE"])
    @require_scope("posts:write")
    def modify_or_delete_post(post_id: str):
        if not POSITIVE_ID_RE.fullmatch(post_id):
            return problem(400, "INVALID_POST_ID", "Post ID must be a positive integer")

        patch_data = None
        if request.method == "PATCH":
            if not request.is_json:
                return problem(
                    415, "UNSUPPORTED_MEDIA_TYPE", "Content-Type must be application/json"
                )
            patch_data = validate_post_payload(partial=True)
            if patch_data is None:
                return problem(400, "INVALID_POST", "Invalid update payload")

        db = get_db()
        with db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT * FROM posts WHERE id = ?", (int(post_id),)
            ).fetchone()
            if existing is None:
                return problem(404, "POST_NOT_FOUND", "Post not found")
            if existing["author_id"] != g.auth_user["id"]:
                return problem(403, "FORBIDDEN", "Only the post author may edit or delete it")

            if request.method == "DELETE":
                db.execute("DELETE FROM posts WHERE id = ?", (existing["id"],))
                return "", 204

            updated = db.execute(
                "UPDATE posts SET content = ?, visibility = ?, updated_at = ? "
                "WHERE id = ? RETURNING *",
                (
                    patch_data.get("content", existing["content"]),
                    patch_data.get("visibility", existing["visibility"]),
                    utc_now_iso(),
                    existing["id"],
                ),
            ).fetchone()
        return jsonify(dict(updated)), 200

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=8443, ssl_context="adhoc", debug=False)
