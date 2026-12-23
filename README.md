# ShopLab — E-commerce Business Logic Training Lab

A deliberately vulnerable, local-only training app for five business-logic classes:
1. Price / quantity tampering
2. Coupon reuse
3. Checkout workflow bypass
4. Voucher race condition
5. Per-customer purchase-limit bypass

**Safety:** This app is for localhost / isolated lab use only. It has no real payment gateway, shipping integration, external callbacks, or real customer data. Docker binds only to `127.0.0.1`. Do not expose it to a public network.

## Start (Docker Desktop)
1. Install Docker Desktop and start its Linux engine.
2. In PowerShell, open the project directory and create `.env` from the example: `Copy-Item .env.example .env`.
3. Replace the three example secrets in `.env` with independently generated random values (at least 32 characters each). Do not commit `.env` or share its contents.
4. On startup, a one-shot permissions helper adjusts ownership of the existing `shoplab_data` volume for the non-root app user. It preserves the SQLite database; do not use `docker compose down -v`.
5. Run `docker compose up --build -d`.
5. Open `http://127.0.0.1:5000`.
6. Select Alice or Bob. These are demo identities, not real password-protected accounts.

Stop:
```powershell
docker compose down
```
Reset lab data with the **Reset lab data** button in the ShopLab page. State-changing requests require a session CSRF token; a bare PowerShell POST is intentionally rejected.

## Run without Docker
Set a strong session secret before starting the app:
```powershell
$env:SHOPLAB_SECRET = py -c "import secrets; print(secrets.token_urlsafe(48))"
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
py app.py
```
The Docker manager and isolated target features require the Compose stack. The core web app can run without them.

## Modes
- **Vulnerable** (default): intentional weaknesses for learning.
- **Secure**: server-side validation and protections for comparison.
Use the mode selector in the web UI. Reset between exercises.

## Dollars and cents — both formats supported

ShopLab accepts both human-readable dollars and integer cents. You do not need to convert values manually in the interface.

For the price-tampering endpoint (`POST /api/cart/update`):

Dollars:
```json
{"product_id":101,"quantity":1,"unit_price":"10.00","price_unit":"dollars"}
```

Cents:
```json
{"product_id":101,"quantity":1,"unit_price":1000,"price_unit":"cents"}
```

You can also send the explicit legacy field `unit_price_cents: 1000`. The coupon preview endpoint accepts `subtotal` + `subtotal_unit` or `subtotal_cents`. The voucher endpoint accepts `amount` + `amount_unit` or `amount_cents`.

API responses retain the exact integer `*_cents` fields for technical testing and also include readable dollar strings such as `total: "$10.00"` and `total_dollars: "10.00"`. Dollar input is parsed with Python Decimal to avoid floating-point rounding errors. Values with more than two decimal places are rejected.

For Burp Suite, keep the `price_unit` / `amount_unit` field with the amount so the server knows how to interpret the number. This is intentionally explicit: `10` dollars and `10` cents are different values.

## CSRF protection and Burp Suite
The browser interface sends a session-bound `X-CSRF-Token` header on state-changing requests. When replaying a POST in Burp, keep that header from the captured request. A request without a valid token is rejected.

1. Configure Firefox proxy to `127.0.0.1:8080` if Burp Proxy listener is on port 8080.
2. Open the ShopLab page through Firefox.
3. Use the app and capture requests to `/api/...`.
4. Send requests to Repeater and compare Vulnerable vs Secure mode.
5. All requests are JSON unless stated otherwise.

## Lab map and seeded data
- Alice: demo user id 1; Bob: demo user id 2; no real authentication
- Gaming Laptop: product 101, $1,200, max 2 per customer
- Limited Edition GPU: product 202, $800, max 1 per customer
- Wireless Mouse: product 303, $50, max 5 per customer
- `WELCOME20`: 20% off, one redemption per user in Secure mode
- `STACK10`: 10% off, one redemption per user in Secure mode
- `GIFT-500`: $500 simulated voucher

## Five exercises

### 1. Price / quantity tampering
Capture `POST /api/cart/update`.
Vulnerable request:
```http
POST /api/cart/update
Content-Type: application/json

{"product_id":101,"quantity":1,"unit_price":"1.00","price_unit":"dollars"}
```
Expected vulnerable result: total is calculated from the client-supplied price.
Secure mode ignores `unit_price` and uses the catalog price. Also test quantity `-1`; secure mode rejects it.
**Lesson:** never trust price or quantity values from the browser.

### 2. Coupon abuse
Capture `POST /api/checkout`.
```json
{"product_id":303,"quantity":1,"coupon":"WELCOME20"}
```
In Vulnerable mode, create multiple orders with the same coupon as Alice. In Secure mode, the second use is rejected. Switch to Bob to see that the one-use rule is per account.
**Lesson:** enforce coupon limits server-side and record redemption atomically.

### 3. Workflow bypass
Create an order using `POST /api/checkout`, then send:
```json
{"order_id":"YOUR_ORDER_ID"}
```
to `POST /api/order/confirm` without calling the payment simulation endpoint.
Vulnerable mode confirms it; Secure mode rejects unpaid orders.
For a successful secure flow, call `POST /api/payment/simulate` first, then confirm.
**Lesson:** every state transition must validate server-side prerequisites.

### 4. Race condition
Reset the lab first. Send two simultaneous requests to `POST /api/voucher/redeem`:
```json
{"voucher":"GIFT-500","order_id":"race-A","amount":"500.00","amount_unit":"dollars"}
```
and
```json
{"voucher":"GIFT-500","order_id":"race-B","amount":"500.00","amount_unit":"dollars"}
```
In Vulnerable mode, the intentional delay creates a check-then-act race window. In Secure mode, the atomic transaction and conditional update allow only one redemption.
**Lesson:** use atomic conditional updates, transactions, and uniqueness/idempotency controls.
Do not run race tests against real payment systems or third-party sites.

### 5. Purchase-limit bypass
Create orders for product 202:
```json
{"product_id":202,"quantity":2}
```
Vulnerable mode accepts quantity above the per-customer limit. Secure mode rejects it. Also test two separate orders of quantity 1: Secure mode rejects the second because the total per-user limit is one.
**Lesson:** enforce cumulative limits on the server, not only in the HTML or JavaScript.

## API quick reference
- `GET /api/products`
- `POST /api/cart/update`
- `POST /api/coupons/apply`
- `POST /api/checkout`
- `POST /api/order/confirm`
- `POST /api/payment/simulate` (simulation only)
- `POST /api/voucher/redeem`
- `POST /api/reset`
- `GET /health`


## Isolated Docker challenge environments (experimental)

ShopLab now includes a separate Docker manager for one starter target. The Flask web app does **not** mount the Docker socket. A socket-proxy service exposes only the Docker API categories required by the manager, and the manager accepts only the repository's fixed challenge allowlist.

### First-time setup (PowerShell)

1. Create a local .env file from the example:
   ~~~powershell
   Copy-Item .env.example .env
   ~~~
2. Open .env and replace the example manager token with a long random value. Generate one with:
   ~~~powershell
   py -c "import secrets; print(secrets.token_urlsafe(48))"
   ~~~
3. Add `SHOPLAB_GATEWAY_SECRET` to `.env` with a random value of at least 32 characters. Generate one with `py -c "import secrets; print(secrets.token_urlsafe(48))"`.
4. Build the approved starter target image:
   ~~~powershell
   docker compose --profile images build challenge-image
   ~~~
5. Start ShopLab, its manager, the restricted socket proxy, and the local gateway:
   ~~~powershell
   docker compose up --build -d
   ~~~
6. Open `http://127.0.0.1:5000`, choose Alice or Bob, select **Launch lab**, then **Open target**. The gateway is available only on this computer.

Stop a player's lab from the same section. To stop all ShopLab services:
~~~powershell
docker compose down
~~~

### What happens when a player launches a lab?

- ShopLab sends the selected challenge ID and current demo-user ID to the private manager API.
- The manager checks a fixed allowlist; the browser cannot choose an image, command, port mapping, volume, or Docker option.
- The manager creates one container and one Docker network for that demo user and challenge.
- The network is marked internal, and the container has no published host port, no capabilities, no writable root filesystem, no privilege escalation, and fixed CPU / memory / process limits.
- Repeated launches reuse the player's existing container. Stopping removes the container and its private network.
- A maximum of three running managed labs is enforced per demo user.

### Local browser gateway (experimental)

The unprivileged NGINX ingress is the only service that publishes host ports: `127.0.0.1:5000` for ShopLab and `127.0.0.1:5001` for the target gateway. ShopLab and the gateway themselves have no published host ports and remain on the internal application network. The ingress uses fixed upstreams only; it is not a general-purpose forward proxy. It receives no Docker socket. When a target starts, the manager attaches the trusted gateway container to that target's private network; when the target stops, it disconnects the gateway before deleting the network. The gateway validates a signed HMAC capability issued by the Flask app, checks its 10-minute expiry, and routes only to the fixed `web-starter` target for the identity in that token. Target container ports are not published and container IPs are not returned to the browser.

Set `SHOPLAB_GATEWAY_SECRET` in `.env` to a random value of at least 32 characters. The app and gateway share this secret. The access URL is a bearer capability: do not share it. The ingress publishes only loopback addresses; do not change these bindings to `0.0.0.0`. The gateway is trusted and can reach active private target networks while attached. This is a local development bridge, **not production multi-tenant authentication**. Alice/Bob remain demo identities; tokens are not bound to real accounts. Keep the entire stack on localhost and do not deploy it publicly.

### Security boundary

This is an experimental **local training feature**, not a production multi-tenant hosting service. Docker API access is extremely powerful: compromise of the manager or its socket proxy can still threaten the Docker host. Run this only on a dedicated disposable lab VM / machine, never on a computer holding production workloads or sensitive data. Do not publish the manager or socket-proxy ports, do not expose ShopLab publicly, and do not run untrusted challenge images. The current Alice/Bob demo identity system is not real user authentication; production player isolation requires proper accounts and authorization before any public deployment.

## Important implementation notes
This is an educational deliberately vulnerable app, not production commerce software. The secure mode is a teaching reference, not a production security certification. The SQLite database is local. The app intentionally omits real payment processing, inventory reservation, email, shipping, and account registration.
