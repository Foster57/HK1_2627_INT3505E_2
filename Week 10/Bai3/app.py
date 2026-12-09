from time import sleep

from flask import Flask, jsonify
from prometheus_flask_exporter import PrometheusMetrics

LATENCY_BUCKETS = (0.01, 0.025, 0.05, 0.075, 0.1, 0.15, 0.25, 0.35, 0.5, 0.75, 1.0, 2.0)

app = Flask(__name__)
metrics = PrometheusMetrics(
    app,
    group_by="url_rule",
    excluded_paths=[r"^/healthz$", r"^/metrics$"],
    buckets=LATENCY_BUCKETS,
)


@app.get("/healthz")
def healthz():
    return jsonify(status="ok"), 200


@app.get("/api/orders/<int:order_id>")
def get_order(order_id: int):
    # Deterministic latency/fault profiles for RED monitoring demo:
    # - order 1: fast healthy response (~35 ms, HTTP 200)
    # - order 2: slow response (~330 ms > 250 ms SLO, HTTP 200)
    # - order 3: upstream failure (~75 ms, HTTP 503)
    if order_id == 1:
        sleep(0.035)
        return jsonify(id=1, item="Wireless Keyboard", status="confirmed"), 200
    if order_id == 2:
        sleep(0.33)
        return jsonify(id=2, item="4K Monitor", status="confirmed"), 200
    if order_id == 3:
        sleep(0.075)
        return jsonify(error="inventory upstream unavailable"), 503
    return jsonify(error="order not found"), 404


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8003, threaded=True)
