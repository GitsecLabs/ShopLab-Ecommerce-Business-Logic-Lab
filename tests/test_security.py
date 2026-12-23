import os
import re
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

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
