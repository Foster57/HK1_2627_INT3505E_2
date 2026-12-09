import unittest

from app import create_app


class HealthCheckTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

    def test_healthz_returns_200_ok(self):
        res = self.client.get("/healthz")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json(), {"status": "ok"})

    def test_index_returns_service_metadata(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        payload = res.get_json()
        self.assertEqual(payload["service"], "week10-bai1-api")
        self.assertEqual(payload["version"], "1.0.0")


if __name__ == "__main__":
    unittest.main()
