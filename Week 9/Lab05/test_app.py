import pytest
import app as lab5_app


@pytest.fixture(autouse=True)
def reset_stores():
    lab5_app.V1_STORE.clear()
    lab5_app.V1_STORE.update(
        {
            1: {"id": 1, "full_name": "Văn Nguyễn", "email": "a@vnu.vn"},
            2: {"id": 2, "full_name": "Trang Trần", "email": "b@vnu.vn"},
        }
    )
    lab5_app.V2_STORE.clear()
    lab5_app.V2_STORE.update(
        {
            1: {"id": 1, "first_name": "Văn", "last_name": "Nguyễn", "email": "a@vnu.vn"},
        }
    )
    lab5_app._NEXT_ID = 3


@pytest.fixture
def client():
    lab5_app.app.config["TESTING"] = True
    with lab5_app.app.test_client() as client:
        yield client


def test_query_param_v1_and_v2(client):
    r1 = client.get("/users/1?version=1")
    assert r1.status_code == 200
    assert r1.headers["X-API-Version-Served"] == "1"
    assert r1.headers["X-Version-Source"] == "query"
    assert r1.get_json()["full_name"] == "Văn Nguyễn"

    r2 = client.get("/users/1?v=2")
    assert r2.status_code == 200
    assert r2.headers["X-API-Version-Served"] == "2"
    assert r2.get_json()["first_name"] == "Văn"


def test_unsupported_query_version_returns_400(client):
    resp = client.get("/users/1?version=99")
    assert resp.status_code == 400
    assert resp.get_json() == {"error": "unsupported version"}


def test_media_type_negotiation_v1_and_v2(client):
    r1 = client.get("/users/1", headers={"Accept": "application/vnd.acme.user.v1+json"})
    assert r1.status_code == 200
    assert r1.headers["Content-Type"] == "application/vnd.acme.user.v1+json"
    assert r1.headers["Vary"] == "Accept"
    assert r1.get_json()["full_name"] == "Văn Nguyễn"

    r2 = client.get("/users/1", headers={"Accept": "application/vnd.acme.user.v2+json"})
    assert r2.status_code == 200
    assert r2.headers["Content-Type"] == "application/vnd.acme.user.v2+json"
    assert r2.get_json()["last_name"] == "Nguyễn"


def test_unsupported_media_type_returns_406(client):
    resp = client.get("/users/1", headers={"Accept": "application/vnd.acme.user.v99+json"})
    assert resp.status_code == 406


def test_read_then_write_lazy_migration(client):
    assert 2 not in lab5_app.V2_STORE
    resp = client.get("/users/2?v=2")
    assert resp.status_code == 200
    assert resp.get_json() == {
        "id": 2,
        "first_name": "Trang",
        "last_name": "Trần",
        "email": "b@vnu.vn",
    }
    # Verify lazy migration persisted to V2_STORE
    assert 2 in lab5_app.V2_STORE


def test_dual_write_on_create(client):
    resp = client.post(
        "/users?v=2",
        json={"first_name": "Minh", "last_name": "Lê", "email": "c@vnu.vn"},
    )
    assert resp.status_code == 201
    created = resp.get_json()
    uid = created["id"]
    assert uid in lab5_app.V1_STORE
    assert uid in lab5_app.V2_STORE
    assert lab5_app.V1_STORE[uid]["full_name"] == "Minh Lê"
