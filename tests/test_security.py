import base64
import json
import os
import re
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

_TEST_DATA = tempfile.TemporaryDirectory(prefix="shoplab-tests-")
os.environ["SHOPLAB_DATA_DIR"] = _TEST_DATA.name
os.environ["SHOPLAB_SECRET"] = "shoplab-test-secret-" + ("x" * 40)

from app import app, db  # noqa: E402


class ShopLabSecurityTests(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True)
        with db() as connection:
            connection.execute("DELETE FROM orders")
            connection.execute("DELETE FROM coupon_redemptions")
            connection.execute("DELETE FROM voucher_uses")
            connection.execute("DELETE FROM ctf_solves")
            connection.execute("UPDATE coupons SET uses=0")
            connection.execute("UPDATE vouchers SET balance_cents=50000, redeemed=0")
            connection.commit()
        self.client, self.token = self.make_secure_client()

    def make_secure_client(self):
        client = app.test_client()
        page = client.get("/")
        self.assertEqual(page.status_code, 200)
        match = re.search(r'<meta name="csrf-token" content="([^"]+)"', page.get_data(as_text=True))
        self.assertIsNotNone(match, "The page must expose its session CSRF token to the browser.")
        token = match.group(1)
        with client.session_transaction() as session:
            session["user_id"] = 1
            session["username"] = "alice"
            session["mode"] = "secure"
        return client, token

    def post_json(self, client, token, path, payload):
        return client.post(
            path,
            json=payload,
            headers={"X-CSRF-Token": token},
        )

    def switch_identity(self, client, username):
        # Exercise the actual browser form and CSRF protection, not a fabricated session.
        page = client.get("/")
        token = re.search(r'<meta name="csrf-token" content="([^"]+)"',
                          page.get_data(as_text=True)).group(1)
        response = client.post("/login", data={"username": username, "csrf_token": token},
                               follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True), token

    def test_demo_identity_dropdown_matches_active_session(self):
        client = app.test_client()
        html = client.get("/").get_data(as_text=True)
        self.assertIn('<option value="alice" selected>', html)
        self.assertNotIn('<option value="bob" selected>', html)
        html, _ = self.switch_identity(client, "bob")
        self.assertIn('<option value="bob" selected>', html)
        self.assertNotIn('<option value="alice" selected>', html)
        self.assertIn('id="active-identity">Bob</h2>', html)
        html, _ = self.switch_identity(client, "alice")
        self.assertIn('<option value="alice" selected>', html)
        self.assertIn('id="active-identity">Alice</h2>', html)

    def test_account_specific_pages_and_environment_status_are_not_cached(self):
        for path in ("/", "/api/environments", "/api/ctf/challenges"):
            with patch("app.manager_request", return_value=({"environments": []}, 200)):
                response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertIn("no-store", response.headers.get("Cache-Control", ""))

    def test_lab_lifecycle_is_scoped_to_current_demo_identity(self):
        challenge = "web-starter"
        alice_env = {"challenge_id": challenge, "container_id": "alice-container",
                     "status": "running"}
        bob_env = {"challenge_id": challenge, "container_id": "bob-container",
                   "status": "running"}
        environments = {"1": alice_env}

        def fake_manager(path, method="GET", payload=None):
            if method == "GET":
                uid = path.rsplit("/", 1)[1]
                return {"environments": [environments[uid]] if uid in environments else []}, 200
            if method == "POST":
                self.assertEqual(path, "/v1/environments/start")
                self.assertEqual(payload["challenge_id"], challenge)
                uid = payload["user_id"]
                self.assertEqual(uid, "2")
                environments[uid] = bob_env
                return bob_env, 201
            if method == "DELETE":
                self.assertEqual(path, "/v1/environments/2/web-starter")
                environments.pop("2")
                return {"status": "stopped"}, 200
            self.fail(f"Unexpected manager request: {method} {path}")

        browser = app.test_client()
        second_browser = app.test_client()
        with patch("app.manager_request", side_effect=fake_manager), \
                patch.dict(os.environ, {"SHOPLAB_GATEWAY_SECRET": "test-only-" + "s" * 40}):
            _, alice_token = self.switch_identity(browser, "alice")
            self.assertEqual(browser.get("/api/environments").get_json()["environments"], [alice_env])

            _, bob_token = self.switch_identity(browser, "bob")
            self.assertEqual(browser.get("/api/environments").get_json()["environments"], [])
            # The session, not an arbitrary supplied user ID, must select the environment.
            self.assertEqual(self.post_json(browser, bob_token, "/api/environments/access",
                                            {"user_id": "1"}).status_code, 409)
            self.assertEqual(second_browser.get("/api/environments").get_json()["environments"], [alice_env])

            started = self.post_json(browser, bob_token, "/api/environments/start",
                                     {"challenge_id": challenge, "user_id": "1"})
            self.assertEqual(started.status_code, 201)
            self.assertEqual(browser.get("/api/environments").get_json()["environments"], [bob_env])
            access = self.post_json(browser, bob_token, "/api/environments/access", {"user_id": "1"})
            self.assertEqual(access.status_code, 200)
            signed = access.get_json()["url"].split("/lab/", 1)[1].rstrip("/")
            payload, _signature = signed.split(".", 1)
            claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
            self.assertEqual(claims["uid"], "2")
            self.assertEqual(claims["cid"], challenge)

            _, alice_token = self.switch_identity(browser, "alice")
            self.assertEqual(browser.get("/api/environments").get_json()["environments"], [alice_env])
            self.assertEqual(environments["2"], bob_env)
            _, bob_token = self.switch_identity(browser, "bob")
            stopped = self.post_json(browser, bob_token, "/api/environments/stop",
                                     {"challenge_id": challenge, "user_id": "1"})
            self.assertEqual(stopped.status_code, 200)
            self.assertEqual(browser.get("/api/environments").get_json()["environments"], [])
            self.assertEqual(second_browser.get("/api/environments").get_json()["environments"], [alice_env])

    def test_state_changing_request_requires_csrf_token(self):
        response = self.client.post("/api/reset", json={})
        self.assertEqual(response.status_code, 400)
        self.assertIn("CSRF", response.get_json()["error"])

    def test_secure_cart_ignores_client_supplied_price(self):
        response = self.post_json(
            self.client, self.token, "/api/cart/update",
            {"product_id": 101, "quantity": 1, "unit_price": "1.00", "price_unit": "dollars"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["unit_price_cents"], 120000)

    def test_secure_checkout_enforces_purchase_limit_under_concurrency(self):
        clients = [self.make_secure_client(), self.make_secure_client()]

        def submit(pair):
            client, token = pair
            return self.post_json(
                client, token, "/api/checkout",
                {"product_id": 202, "quantity": 1},
            ).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = sorted(pool.map(submit, clients))
        self.assertEqual(statuses, [201, 409])

    def test_secure_checkout_enforces_single_use_coupon_under_concurrency(self):
        clients = [self.make_secure_client(), self.make_secure_client()]

        def submit(pair):
            client, token = pair
            return self.post_json(
                client, token, "/api/checkout",
                {"product_id": 303, "quantity": 1, "coupon": "WELCOME20"},
            ).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = sorted(pool.map(submit, clients))
        self.assertEqual(statuses, [201, 409])


if __name__ == "__main__":
    unittest.main()
