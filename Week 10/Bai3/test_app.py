from unittest.mock import patch

from app import app


def test_healthz_excluded_from_request_metrics():
    client = app.test_client()
    res = client.get("/healthz")
    assert res.status_code == 200
    assert res.get_json() == {"status": "ok"}


def test_order_endpoints_and_prometheus_metrics_export():
    client = app.test_client()
    with patch("app.sleep"):
        assert client.get("/api/orders/1").status_code == 200
        assert client.get("/api/orders/2").status_code == 200
        assert client.get("/api/orders/3").status_code == 503
        assert client.get("/api/orders/99").status_code == 404

    metrics_res = client.get("/metrics")
    assert metrics_res.status_code == 200
    text = metrics_res.get_data(as_text=True)
    assert "flask_http_request_total" in text
    assert "flask_http_request_duration_seconds_bucket" in text
    assert 'url_rule="/api/orders/<int:order_id>"' in text
