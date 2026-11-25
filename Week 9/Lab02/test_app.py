import pytest
from app import app


@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.test_client() as client:
        yield client


def test_default_version_is_v2(client):
    resp = client.get("/users/1")
    assert resp.status_code == 200
    assert resp.headers["X-API-Version-Served"] == "2"
    data = resp.get_json()
    assert data == {
        "id": 1,
        "first_name": "Văn",
        "last_name": "Nguyễn",
        "email": "a@vnu.vn",
    }


def test_explicit_v1(client):
    resp = client.get("/users/1", headers={"X-API-Version": "1"})
    assert resp.status_code == 200
    assert resp.headers["X-API-Version-Served"] == "1"
    data = resp.get_json()
    assert data == {"id": 1, "full_name": "Văn Nguyễn"}


def test_dated_version(client):
    resp = client.get("/users/1", headers={"X-API-Version": "2024-06-20"})
    assert resp.status_code == 200
    assert resp.headers["X-API-Version-Served"] == "2024-06-20"
    data = resp.get_json()
    assert data["first_name"] == "Văn"
    assert data["api_revision"] == "2024-06-20"


def test_unsupported_version_returns_400(client):
    resp = client.get("/users/1", headers={"X-API-Version": "99"})
    assert resp.status_code == 400
    assert resp.get_json() == {"error": "unsupported version"}
    assert "X-API-Version-Served" not in resp.headers


def test_user_not_found_returns_404(client):
    resp = client.get("/users/999")
    assert resp.status_code == 404
    assert resp.headers["X-API-Version-Served"] == "2"
    assert resp.get_json() == {"error": "not found"}
