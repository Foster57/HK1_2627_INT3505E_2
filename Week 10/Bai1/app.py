from flask import Flask, jsonify


def create_app() -> Flask:
    application = Flask(__name__)

    @application.get("/")
    def index():
        return jsonify(service="week10-bai1-api", version="1.0.0"), 200

    @application.get("/healthz")
    def healthz():
        return jsonify(status="ok"), 200

    return application


app = create_app()


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8000)
