import hashlib
import pytest

from app import app
import gateway


@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.test_client() as client:
        yield client


def _find_account_for_bucket(target_in_v2: bool, percent: int = 5) -> str:
    for i in range(1, 500):
        acct = f"acct_user_{i}"
        h = int(hashlib.md5(acct.encode()).hexdigest(), 16) % 100
        if (h < percent) == target_in_v2:
            return acct
    raise RuntimeError("Could not find matching account")


def test_cohort_beta_routes_to_v2(client):
    resp = client.post(
        "/orders",
        headers={"X-Cohort": "beta"},
        json={"account_id": "any", "amount": 10},
    )
    assert resp.status_code == 201
    assert resp.headers["X-Order-Handler"] == "v2"
    assert resp.get_json()["version"] == "v2"


def test_force_account_routes_to_v2(client):
    resp = client.post("/orders", json={"account_id": "acct_42", "amount": 25})
    assert resp.status_code == 201
    assert resp.headers["X-Order-Handler"] == "v2"
    data = resp.get_json()
    assert data["version"] == "v2"
    assert data["amount_cents"] == 2500


def test_deterministic_bucket_routing_at_5_percent(client):
    v2_acct = _find_account_for_bucket(target_in_v2=True, percent=5)
    v1_acct = _find_account_for_bucket(target_in_v2=False, percent=5)

    r_v2 = client.post("/orders", json={"account_id": v2_acct, "amount": 1})
    assert r_v2.status_code == 201
    assert r_v2.headers["X-Order-Handler"] == "v2"

    r_v1 = client.post("/orders", json={"account_id": v1_acct, "amount": 1})
    assert r_v1.status_code == 200
    assert r_v1.headers["X-Order-Handler"] == "v1"


def test_rollout_100_percent_routes_all_to_v2(client, monkeypatch):
    monkeypatch.setattr(gateway, "V2_PERCENT", 100)
    resp = client.post("/orders", json={"account_id": "ordinary_acct", "amount": 5})
    assert resp.status_code == 201
    assert resp.headers["X-Order-Handler"] == "v2"


def test_rollout_0_percent_still_respects_cohort_and_allowlist(client, monkeypatch):
    monkeypatch.setattr(gateway, "V2_PERCENT", 0)

    r_ord = client.post("/orders", json={"account_id": "ordinary_acct", "amount": 5})
    assert r_ord.status_code == 200
    assert r_ord.headers["X-Order-Handler"] == "v1"

    r_cohort = client.post(
        "/orders",
        headers={"X-Cohort": "internal"},
        json={"account_id": "ordinary_acct", "amount": 5},
    )
    assert r_cohort.status_code == 201
    assert r_cohort.headers["X-Order-Handler"] == "v2"

    r_force = client.post("/orders", json={"account_id": "acct_99", "amount": 5})
    assert r_force.status_code == 201
    assert r_force.headers["X-Order-Handler"] == "v2"
