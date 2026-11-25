import logging
from flask import Flask, jsonify, request

from gateway import dispatch

logging.basicConfig(level=logging.INFO)
app = Flask(__name__)


@app.route("/orders", methods=["POST"])
def create_order():
    body = request.get_json(silent=True) or {}
    which, result = dispatch(body)
    resp = jsonify(result)
    resp.headers["X-Order-Handler"] = which
    return resp, (201 if which == "v2" else 200)


if __name__ == "__main__":
    app.run(debug=True, port=5000)
