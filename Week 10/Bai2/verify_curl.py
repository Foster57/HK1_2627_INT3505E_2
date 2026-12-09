import json
import os
import secrets
import shutil
import subprocess
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

from werkzeug.serving import WSGIRequestHandler, make_server

from app import create_app


class SilentRequestHandler(WSGIRequestHandler):
    def log_request(self, code="-", size="-"):
        pass


@contextmanager
def run_test_server(app, use_tls: bool = False):
    scheme = "https" if use_tls else "http"
    ssl_ctx = "adhoc" if use_tls else None
    with make_server(
        "127.0.0.1",
        0,
        app,
        request_handler=SilentRequestHandler,
        ssl_context=ssl_ctx,
    ) as httpd:
        worker = Thread(target=httpd.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"{scheme}://127.0.0.1:{httpd.server_port}"
        finally:
            httpd.shutdown()
            worker.join()


def call_curl(
    url: str,
    expected_status: int,
    method: str = "GET",
    bearer_token: str | None = None,
    json_body: dict | None = None,
):
    curl_bin = shutil.which("curl.exe") or shutil.which("curl")
    if not curl_bin:
        raise RuntimeError("curl executable not found in PATH")

    cmd = [
        curl_bin,
        "--disable",
        "--silent",
        "--show-error",
        "--include",
        "--noproxy",
        "*",
        "--max-time",
        "5",
    ]
    if url.startswith("https://127.0.0.1:"):
        cmd.append("--insecure")
    cmd.extend(["--request", method, url])

    if bearer_token is not None:
        cmd.extend(["--header", f"Authorization: Bearer {bearer_token}"])

    stdin_bytes = None
    if json_body is not None:
        cmd.extend(["--header", "Content-Type: application/json", "--data-binary", "@-"])
        stdin_bytes = json.dumps(json_body).encode("utf-8")

    proc = subprocess.run(cmd, input=stdin_bytes, capture_output=True)
    if proc.returncode != 0:
        err_text = proc.stderr.decode("utf-8", errors="replace")
        raise RuntimeError(f"curl failed ({proc.returncode}): {err_text}")

    raw_header, _, raw_body = proc.stdout.partition(b"\r\n\r\n")
    lines = raw_header.decode("iso-8859-1").split("\r\n")
    status_code = int(lines[0].split()[1])
    assert status_code == expected_status, (
        f"{method} {url}: expected HTTP {expected_status}, got {status_code}"
    )

    headers = {}
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()

    content_type = headers.get("content-type", "")
    parsed_json = None
    if raw_body and "json" in content_type:
        parsed_json = json.loads(raw_body.decode("utf-8"))
    return headers, parsed_json


def run_all_checks(app) -> list[str]:
    results = []
    pw = secrets.token_urlsafe(18)
    cli = app.test_cli_runner()
    for email, extra in [
        ("author@example.invalid", []),
        ("member@example.invalid", []),
        ("admin@example.invalid", ["--admin"]),
    ]:
        res = cli.invoke(args=["create-user", email, "--password", pw, *extra])
        assert res.exit_code == 0, f"CLI create-user failed: {res.output}"

    # Layer 2a: HTTP -> HTTPS redirect
    with run_test_server(app, use_tls=False) as http_base:
        redir_headers, _ = call_curl(f"{http_base}/posts/1", 302)
        assert redir_headers["location"].startswith("https://")

    with run_test_server(app, use_tls=True) as https_base:
        # Missing or invalid JWT -> 401
        call_curl(f"{https_base}/posts/1", 401)
        call_curl(f"{https_base}/posts/1", 401, bearer_token="malformed.jwt.token")

        # Login for author, member, admin
        sec_headers, author = call_curl(
            f"{https_base}/auth/login",
            200,
            method="POST",
            json_body={"email": "author@example.invalid", "password": pw},
        )
        _, member = call_curl(
            f"{https_base}/auth/login",
            200,
            method="POST",
            json_body={"email": "member@example.invalid", "password": pw},
        )
        _, admin = call_curl(
            f"{https_base}/auth/login",
            200,
            method="POST",
            json_body={"email": "admin@example.invalid", "password": pw},
        )

        # Layer 2b: Verify security headers on HTTPS
        assert "max-age=" in sec_headers["strict-transport-security"]
        assert "default-src 'none'" in sec_headers["content-security-policy"]
        assert sec_headers["x-content-type-options"] == "nosniff"
        assert sec_headers["referrer-policy"] == "no-referrer"
        assert sec_headers["cache-control"] == "no-store"
        results.append(
            "PASS [Layer 2 - HTTPS & Headers]: HTTP->HTTPS 302, HSTS, CSP, nosniff, Referrer-Policy, Cache-Control: no-store"
        )

        author_token = author["access_token"]
        member_token = member["access_token"]
        admin_token = admin["access_token"]

        # Layer 4a: Input validation (counts 2 requests against author's 10/min POST /posts quota)
        call_curl(f"{https_base}/posts", 400, "POST", author_token, {"content": 999})
        call_curl(
            f"{https_base}/posts",
            400,
            "POST",
            author_token,
            {"content": "hello", "visibility": "friends_only"},
        )
        results.append(
            "PASS [Layer 4 - Input Validation]: invalid field types and visibility rejected with 400"
        )

        # Layer 4b: JWT, BOLA ownership, admin read-only on private post, and full CRUD
        # Request #3 to POST /posts for author
        _, created = call_curl(
            f"{https_base}/posts",
            201,
            "POST",
            author_token,
            {"content": "Private note", "visibility": "private"},
        )
        post_url = f"{https_base}/posts/{created['id']}"
        call_curl(post_url, 403, bearer_token=member_token)
        call_curl(post_url, 200, bearer_token=admin_token)
        call_curl(post_url, 403, "PATCH", admin_token, {"content": "Tamper"})
        _, owner_read = call_curl(post_url, 200, bearer_token=author_token)
        assert owner_read["content"] == "Private note"
        _, patched = call_curl(post_url, 200, "PATCH", author_token, {"content": "Updated note"})
        assert patched["content"] == "Updated note"
        call_curl(post_url, 204, "DELETE", author_token)
        call_curl(post_url, 404, bearer_token=author_token)
        results.append(
            "PASS [Layer 4 - JWT & BOLA Authorization]: missing/bad token->401, stranger->403, admin read->200/edit->403, owner CRUD->201/200/204"
        )

        # Layer 4c: Refresh token rotation and token-family revocation on reuse
        first_refresh = {"refresh_token": author["refresh_token"]}
        _, rotated = call_curl(f"{https_base}/auth/refresh", 200, "POST", json_body=first_refresh)
        assert rotated["refresh_token"] != author["refresh_token"]
        call_curl(f"{https_base}/auth/refresh", 401, "POST", json_body=first_refresh)
        call_curl(
            f"{https_base}/auth/refresh",
            401,
            "POST",
            json_body={"refresh_token": rotated["refresh_token"]},
        )
        results.append(
            "PASS [Layer 4 - Refresh Rotation]: single-use rotation->200, replaying old refresh token revokes family->401"
        )

        # Layer 3: Rate limiting (author has used 3 of 10/min on POST /posts; next 7 succeed, 11th -> 429)
        for _ in range(7):
            call_curl(
                f"{https_base}/posts",
                201,
                "POST",
                author_token,
                {"content": "Rate limit test", "visibility": "public"},
            )
        rl_headers, _ = call_curl(
            f"{https_base}/posts",
            429,
            "POST",
            author_token,
            {"content": "11th post should be throttled"},
        )
        assert int(rl_headers["retry-after"]) > 0
        # Independent user quota: member still succeeds
        call_curl(
            f"{https_base}/posts",
            201,
            "POST",
            member_token,
            {"content": "Member post unaffected", "visibility": "public"},
        )
        results.append(
            "PASS [Layer 3 - Rate Limiting]: 11th POST /posts->429 with Retry-After; separate user still->201"
        )

    return results


if __name__ == "__main__":
    summary_lines = []
    with patch.dict(os.environ):
        os.environ.pop("JWT_SECRET", None)
        try:
            create_app()
        except RuntimeError as err:
            assert "JWT_SECRET" in str(err)
            summary_lines.append(
                "PASS [Layer 1 - Secrets]: app refuses startup without >=32-byte JWT_SECRET in environment"
            )
        else:
            raise AssertionError("Expected RuntimeError when JWT_SECRET is missing")

    with TemporaryDirectory() as tmp_dir, patch.dict(
        os.environ,
        {
            "JWT_SECRET": secrets.token_urlsafe(32),
            "BAI2_DATABASE_PATH": str(Path(tmp_dir) / "verify.sqlite3"),
            "BAI2_TRUSTED_HOSTS": "127.0.0.1",
            "RATELIMIT_STORAGE_URI": "memory://",
        },
    ):
        summary_lines.extend(run_all_checks(create_app()))

    for line in summary_lines:
        print(line)
