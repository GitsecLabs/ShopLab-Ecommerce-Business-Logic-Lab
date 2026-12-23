import base64
import hashlib
import hmac
import json
import os
import sys
import time
import unittest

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

    def test_unknown_challenge_is_rejected(self):
        token = self.token({"uid": "1", "cid": "other", "exp": int(time.time()) + 60})
        with self.client:
            response = self.client.get("/lab/" + token + "/")
        self.assertEqual(response.status_code, 403)


if __name__ == "__main__":
    unittest.main()
