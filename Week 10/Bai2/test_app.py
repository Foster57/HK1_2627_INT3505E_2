import os
import secrets
import time
from pathlib import Path
from unittest.mock import patch

import jwt
import pytest

from app import JWT_AUDIENCE, JWT_ISSUER, create_app


@pytest.fixture()
def secured_env(tmp_path: Path):
    secret = secrets.token_urlsafe(36)
    db_file = tmp_path / "test_social.sqlite3"
    with patch.dict(
        os.environ,
        {
            "JWT_SECRET": secret,
            "BAI2_DATABASE_PATH": str(db_file),
            "BAI2_TRUSTED_HOSTS": "localhost,127.0.0.1",
            "RATELIMIT_STORAGE_URI": "memory://",
        },
    ):
        app = create_app()
        runner = app.test_cli_runner()
        pw = "StrongPass#2026!"
        assert runner.invoke(args=["create-user", "alice@example.com", "--password", pw]).exit_code == 0
        assert runner.invoke(args=["create-user", "bob@example.com", "--password", pw]).exit_code == 0
        assert runner.invoke(
            args=["create-user", "admin@example.com", "--password", pw, "--admin"]
        ).exit_code == 0
        yield app, secret, pw


def test_missing_or_short_jwt_secret_fails_fast(tmp_path: Path):
    with patch.dict(os.environ, {"BAI2_DATABASE_PATH": str(tmp_path / "a.db")}, clear=False):
        os.environ.pop("JWT_SECRET", None)
        with pytest.raises(RuntimeError, match="JWT_SECRET"):
            create_app()

    with patch.dict(
        os.environ,
        {"JWT_SECRET": "too-short", "BAI2_DATABASE_PATH": str(tmp_path / "b.db")},
    ):
        with pytest.raises(RuntimeError, match="32 bytes"):
            create_app()


def test_http_redirects_to_https_and_sets_security_headers(secured_env):
    app, _, pw = secured_env
    client = app.test_client()

    # Plain HTTP is redirected to HTTPS by Talisman
    http_res = client.get("/posts/1", base_url="http://localhost")
    assert http_res.status_code == 302
    assert http_res.headers["Location"].startswith("https://")

    # Spoofed X-Forwarded-Proto over plain HTTP must still redirect
    spoofed_res = client.get(
        "/posts/1",
        base_url="http://localhost",
        headers={"X-Forwarded-Proto": "https"},
    )
    assert spoofed_res.status_code == 302

    # HTTPS response includes HSTS, CSP, nosniff, Referrer-Policy, and Cache-Control: no-store
    https_res = client.post(
        "/auth/login",
        base_url="https://localhost",
        json={"email": "alice@example.com", "password": pw},
    )
    assert https_res.status_code == 200
    assert "max-age=" in https_res.headers["Strict-Transport-Security"]
    assert "default-src 'none'" in https_res.headers["Content-Security-Policy"]
    assert https_res.headers["X-Content-Type-Options"] == "nosniff"
    assert https_res.headers["Cache-Control"] == "no-store"


def test_jwt_scope_enforcement_and_bola_protection(secured_env):
    app, secret, pw = secured_env
    client = app.test_client()

    alice_login = client.post(
        "/auth/login",
        base_url="https://localhost",
        json={"email": "alice@example.com", "password": pw},
    ).get_json()
    bob_login = client.post(
        "/auth/login",
        base_url="https://localhost",
        json={"email": "bob@example.com", "password": pw},
    ).get_json()
    admin_login = client.post(
        "/auth/login",
        base_url="https://localhost",
        json={"email": "admin@example.com", "password": pw},
    ).get_json()

    # Read-only JWT cannot create posts (403 INSUFFICIENT_SCOPE)
    now = int(time.time())
    readonly_token = jwt.encode(
        {
            "sub": str(alice_login["user"]["id"]),
            "iss": JWT_ISSUER,
            "aud": JWT_AUDIENCE,
            "iat": now,
            "exp": now + 300,
            "token_use": "access",
            "scope": "posts:read",
        },
        secret,
        algorithm="HS256",
    )
    forbidden_write = client.post(
        "/posts",
        base_url="https://localhost",
        headers={"Authorization": f"Bearer {readonly_token}"},
        json={"content": "Should fail"},
    )
    assert forbidden_write.status_code == 403
    assert forbidden_write.get_json()["code"] == "INSUFFICIENT_SCOPE"

    # Alice creates a private post
    created = client.post(
        "/posts",
        base_url="https://localhost",
        headers={"Authorization": f"Bearer {alice_login['access_token']}"},
        json={"content": "Secret diary", "visibility": "private"},
    )
    assert created.status_code == 201
    post_id = created.get_json()["id"]

    # Bob cannot read Alice's private post (403), Admin CAN read (200), Admin CANNOT edit (403)
    assert (
        client.get(
            f"/posts/{post_id}",
            base_url="https://localhost",
            headers={"Authorization": f"Bearer {bob_login['access_token']}"},
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/posts/{post_id}",
            base_url="https://localhost",
            headers={"Authorization": f"Bearer {admin_login['access_token']}"},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/posts/{post_id}",
            base_url="https://localhost",
            headers={"Authorization": f"Bearer {admin_login['access_token']}"},
            json={"content": "Admin overwrite attempt"},
        ).status_code
        == 403
    )


def test_refresh_token_rotation_and_reuse_revokes_family(secured_env):
    app, _, pw = secured_env
    client = app.test_client()

    tokens_1 = client.post(
        "/auth/login",
        base_url="https://localhost",
        json={"email": "alice@example.com", "password": pw},
    ).get_json()

    # Rotate once -> 200 OK
    rot_res = client.post(
        "/auth/refresh",
        base_url="https://localhost",
        json={"refresh_token": tokens_1["refresh_token"]},
    )
    assert rot_res.status_code == 200
    tokens_2 = rot_res.get_json()
    assert tokens_2["refresh_token"] != tokens_1["refresh_token"]

    # Replay old refresh token -> 401 REFRESH_TOKEN_REUSED and revokes tokens_2 as well!
    replay_res = client.post(
        "/auth/refresh",
        base_url="https://localhost",
        json={"refresh_token": tokens_1["refresh_token"]},
    )
    assert replay_res.status_code == 401
    assert replay_res.get_json()["code"] == "REFRESH_TOKEN_REUSED"

    revoked_res = client.post(
        "/auth/refresh",
        base_url="https://localhost",
        json={"refresh_token": tokens_2["refresh_token"]},
    )
    assert revoked_res.status_code == 401
