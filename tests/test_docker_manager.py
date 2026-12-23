import os
import sys
import unittest

os.environ["SHOPLAB_MANAGER_TOKEN"] = "unit-test-manager-secret-" + ("x" * 40)
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "docker-manager")))
import manager


class DockerManagerApiTests(unittest.TestCase):
    def setUp(self):
        self.client = manager.app.test_client()

    def test_health_is_available(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "ok")

    def test_manager_api_requires_bearer_token(self):
        response = self.client.get("/v1/environments/1")
        self.assertEqual(response.status_code, 401)

    def test_invalid_challenge_is_rejected_before_docker_access(self):
        response = self.client.post(
            "/v1/environments/start",
            headers={"Authorization": "Bearer unit-test-manager-secret-" + ("x" * 40)},
            json={"user_id": "1", "challenge_id": "not-allowlisted"},
        )
        self.assertEqual(response.status_code, 400)

    def test_invalid_user_identifier_is_rejected(self):
        response = self.client.get(
            "/v1/environments/../../root",
            headers={"Authorization": "Bearer unit-test-manager-secret-" + ("x" * 40)},
        )
        self.assertIn(response.status_code, (400, 404))


if __name__ == "__main__":
    unittest.main()
