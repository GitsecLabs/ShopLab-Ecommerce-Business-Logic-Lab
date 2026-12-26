import os
import sys
import unittest
from unittest.mock import Mock, patch
from docker.errors import NotFound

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

    def test_environment_listing_filters_on_active_user_and_managed_label(self):
        docker = Mock()
        docker.containers.list.return_value = []
        with patch.object(manager, "docker_client", return_value=docker):
            response = self.client.get("/v1/environments/2", headers={
                "Authorization": "Bearer " + manager.TOKEN,
            })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["environments"], [])
        docker.containers.list.assert_called_once_with(
            all=True, filters={"label": ["shoplab.user=2", "shoplab.managed=true"]})

    def test_stopping_bob_uses_only_bobs_container_labels_and_network(self):
        docker = Mock()
        docker.containers.list.return_value = []
        docker.networks.get.side_effect = NotFound("Bob has no network")
        with patch.object(manager, "docker_client", return_value=docker):
            response = self.client.delete("/v1/environments/2/web-starter", headers={
                "Authorization": "Bearer " + manager.TOKEN,
            })
        self.assertEqual(response.status_code, 200)
        docker.containers.list.assert_called_once_with(
            all=True, filters={"label": ["shoplab.user=2", "shoplab.challenge=web-starter"]})
        docker.networks.get.assert_called_once_with("slabnet-2-web-starter")

    def test_invalid_user_identifier_is_rejected(self):
        response = self.client.get(
            "/v1/environments/../../root",
            headers={"Authorization": "Bearer unit-test-manager-secret-" + ("x" * 40)},
        )
        self.assertIn(response.status_code, (400, 404))


if __name__ == "__main__":
    unittest.main()
