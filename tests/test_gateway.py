import base64
import hashlib
import hmac
import json
import os
import sys
import time
import unittest
from unittest.mock import patch

os.environ["SHOPLAB_GATEWAY_SECRET"] = "unit-test-gateway-secret-with-32-plus-characters"
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from gateway import gateway


class GatewayTokenTests(unittest.TestCase):
    def setUp(self):
        self.client = gateway.app.test_client()

    def token(self, claims):
        payload = base64.urlsafe_b64encode(json.dumps(claims, separators=(",", ":")).encode()).decode().rstrip("=")
        signature = hmac.new(gateway.SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()
        return payload + "." + signature

    def test_valid_token_passes_signature_and_claim_checks(self):
        token = self.token({"uid": "1", "cid": "web-starter", "exp": int(time.time()) + 60})
        with self.client:
            response = self.client.get("/lab/" + token + "/")
        self.assertNotEqual(response.status_code, 403)

    def test_tampered_signature_is_rejected(self):
        token = self.token({"uid": "1", "cid": "web-starter", "exp": int(time.time()) + 60})
        with self.client:
            response = self.client.get("/lab/" + token[:-1] + ("0" if token[-1] != "0" else "1") + "/")
        self.assertEqual(response.status_code, 403)

    def test_expired_token_is_rejected(self):
        token = self.token({"uid": "1", "cid": "web-starter", "exp": int(time.time()) - 1})
        with self.client:
            response = self.client.get("/lab/" + token + "/")
        self.assertEqual(response.status_code, 403)

    def test_target_cannot_set_cookies_on_the_shoplab_host(self):
        token = self.token({"uid": "1", "cid": "web-starter", "exp": int(time.time()) + 60})

        class FakeUpstream:
            status_code = 200
            headers = {
                "Content-Type": "text/plain",
                "Content-Length": "5",
                "Set-Cookie": "session=attacker-controlled; Path=/",
            }

            def iter_content(self, chunk_size):
                yield b"hello"

            def close(self):
                pass

        with patch("gateway.gateway.requests.request", return_value=FakeUpstream()):
            response = self.client.get("/lab/" + token + "/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_data(), b"hello")
        self.assertIsNone(response.headers.get("Set-Cookie"))

    def test_declared_oversized_target_response_is_rejected(self):
        token = self.token({"uid": "1", "cid": "web-starter", "exp": int(time.time()) + 60})

        class FakeUpstream:
            status_code = 200
            headers = {"Content-Length": str(gateway.MAX_RESPONSE_BYTES + 1)}
            closed = False

            def close(self):
                self.closed = True

        upstream = FakeUpstream()
        with patch("gateway.gateway.requests.request", return_value=upstream):
            response = self.client.get("/lab/" + token + "/")
        self.assertEqual(response.status_code, 502)
        self.assertTrue(upstream.closed)

    def test_unknown_challenge_is_rejected(self):
        token = self.token({"uid": "1", "cid": "other", "exp": int(time.time()) + 60})
        with self.client:
            response = self.client.get("/lab/" + token + "/")
        self.assertEqual(response.status_code, 403)


if __name__ == "__main__":
    unittest.main()
