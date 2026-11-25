from datetime import datetime, timezone
import logging
import pytest

from app import app
import sunset


@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.test_client() as client:
        yield client


def test_v1_before_sunset_returns_200_with_deprecation_headers_and_logs(client, caplog):
    with caplog.at_level(logging.WARNING, logger="sunset"):
        resp = client.get("/api/v1/users/1")

    assert resp.status_code == 200
    assert resp.get_json() == {"id": 1, "full_name": "Nguyễn Văn A"}
    assert resp.headers["Sunset"] == "Thu, 31 Dec 2026 23:59:59 GMT"
    assert resp.headers["Deprecation"] == "true"
    assert resp.headers["Link"] == '</api/v2/users>; rel="successor-version"'
    assert any("deprecated_call /api/v1/users/1" in rec.message for rec in caplog.records)


def test_v0_after_sunset_returns_410_gone(client):
    resp = client.get("/api/v0/users/1")
    assert resp.status_code == 410
    assert resp.get_json() == {
        "error": "gone",
        "sunset": "Mon, 01 Jan 2024 00:00:00 GMT",
        "use_instead": "/api/v2/users",
    }


def test_v1_after_sunset_mocked_time_returns_410(client, monkeypatch):
    class PastSunsetDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2027, 1, 1, 0, 0, 0, tzinfo=timezone.utc)

    monkeypatch.setattr(sunset, "datetime", PastSunsetDateTime)
    resp = client.get("/api/v1/users/1")
    assert resp.status_code == 410
    data = resp.get_json()
    assert data["error"] == "gone"
    assert data["use_instead"] == "/api/v2/users"


def test_v2_has_no_deprecation_headers(client):
    resp = client.get("/api/v2/users/1")
    assert resp.status_code == 200
    assert "Sunset" not in resp.headers
    assert "Deprecation" not in resp.headers
    assert "Link" not in resp.headers
