import os, sqlite3, uuid, threading, time, hashlib, json, hmac, base64, secrets, urllib.request, urllib.error
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from flask import Flask, request, jsonify, render_template, session, redirect, url_for, flash

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("SHOPLAB_DATA_DIR", os.path.join(APP_DIR, "data"))
os.makedirs(DATA_DIR, exist_ok=True)
DB_PATH = os.path.join(DATA_DIR, "shoplab.db")
app = Flask(__name__)
_secret = os.environ.get("SHOPLAB_SECRET", "")
if len(_secret) < 32:
    raise RuntimeError("SHOPLAB_SECRET must be configured with at least 32 characters; refusing to start with an insecure default.")
app.secret_key = _secret
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=os.environ.get("SHOPLAB_COOKIE_SECURE", "0").lower() in ("1", "true", "yes"))
LOCK = threading.Lock()

@contextmanager
def db():
    # Each request gets its own connection; always close it to avoid leaking
    # SQLite file descriptors under repeated API traffic.
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

def init_db():
    with db() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA synchronous=NORMAL")
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE, password TEXT, role TEXT);
        CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY, name TEXT, price_cents INTEGER, stock INTEGER, max_per_user INTEGER);
        CREATE TABLE IF NOT EXISTS coupons(code TEXT PRIMARY KEY, percent INTEGER, max_uses INTEGER, uses INTEGER DEFAULT 0, single_use_per_user INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY, user_id INTEGER, product_id INTEGER, quantity INTEGER, subtotal_cents INTEGER, discount_cents INTEGER, total_cents INTEGER, coupon TEXT, status TEXT, payment_status TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS coupon_redemptions(id INTEGER PRIMARY KEY AUTOINCREMENT, coupon TEXT, user_id INTEGER, order_id TEXT, UNIQUE(coupon,user_id));
        CREATE TABLE IF NOT EXISTS vouchers(code TEXT PRIMARY KEY, balance_cents INTEGER, redeemed INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS voucher_uses(id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT, order_id TEXT, amount_cents INTEGER);
        CREATE TABLE IF NOT EXISTS ctf_challenges(id TEXT PRIMARY KEY, title TEXT NOT NULL, category TEXT NOT NULL, difficulty TEXT NOT NULL, points INTEGER NOT NULL, description TEXT NOT NULL, hint TEXT NOT NULL, flag_hash TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS ctf_solves(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, challenge_id TEXT NOT NULL, solved_at TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(user_id, challenge_id));
        """)
        challenge_rows = [
            ("web-header-01", "Trust the Header?", "Web", "Beginner", 100, "Inspect the training page response and identify the special lab header documented in the challenge brief.", "Open browser DevTools, inspect the response headers, and look for the X-ShopLab-Hint header.", "SHOPLAB{headers_are_clues}"),
            ("api-object-01", "Object Ownership", "API", "Beginner", 150, "The lab exposes two demo customer identities. Find the documented test object identifier belonging to Bob in the API product/order data.", "Switch to Bob's test identity and inspect the API response. This is a simulated object-ownership exercise, not a real account.", "SHOPLAB{check_object_ownership}"),
            ("logic-price-01", "Never Trust the Browser", "Business Logic", "Intermediate", 200, "Use the existing price-tampering exercise. Identify the server-side rule that must override a client-supplied price.", "Compare the same request in Vulnerable and Secure modes. The flag is the principle the secure mode enforces.", "SHOPLAB{server_sets_the_price}")
        ]
        for row in challenge_rows:
            c.execute("INSERT OR IGNORE INTO ctf_challenges(id,title,category,difficulty,points,description,hint,flag_hash) VALUES(?,?,?,?,?,?,?,?)", (*row[:7], hashlib.sha256(row[7].encode()).hexdigest()))
        c.execute("INSERT OR IGNORE INTO users VALUES(1,'alice','labpass','customer')")
        c.execute("INSERT OR IGNORE INTO users VALUES(2,'bob','labpass','customer')")
        c.execute("INSERT OR IGNORE INTO products VALUES(101,'Gaming Laptop',120000,20,2)")
        c.execute("INSERT OR IGNORE INTO products VALUES(202,'Limited Edition GPU',80000,10,1)")
        c.execute("INSERT OR IGNORE INTO products VALUES(303,'Wireless Mouse',5000,100,5)")
        c.execute("INSERT OR IGNORE INTO coupons VALUES('WELCOME20',20,100,0,1)")
        c.execute("INSERT OR IGNORE INTO coupons VALUES('STACK10',10,100,0,1)")
        c.execute("INSERT OR IGNORE INTO vouchers VALUES('GIFT-500',50000,0)")
        c.commit()

def manager_request(path, method="GET", payload=None):
    base = os.environ.get("SHOPLAB_MANAGER_URL", "http://docker-manager:8081").rstrip("/")
    token = os.environ.get("SHOPLAB_MANAGER_TOKEN", "")
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        base + path, data=body, method=method,
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as response:
            return json.loads(response.read().decode("utf-8")), response.status
    except urllib.error.HTTPError as exc:
        try: detail = json.loads(exc.read().decode("utf-8"))
        except Exception: detail = {"error": "Docker manager rejected the request"}
        return detail, exc.code
    except (urllib.error.URLError, TimeoutError):
        return {"error": "Docker manager is unavailable. Start Docker Desktop and the ShopLab Compose services."}, 503

def csrf_token():
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token

@app.context_processor
def inject_csrf_token():
    return {"csrf_token": csrf_token}

@app.before_request
def protect_csrf():
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        expected = session.get("_csrf_token", "")
        supplied = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token", "")
        if not expected or not supplied or not hmac.compare_digest(expected, supplied):
            return jsonify(error="CSRF token missing or invalid"), 400

def mode():
    return session.get("mode", "vulnerable")

def current_user():
    return session.get("user_id", 1)

def money(cents):
    return f"${Decimal(int(cents)) / Decimal(100):,.2f}"

def parse_money(data, amount_key, cents_key, unit_key, default_cents):
    """
    Accept either:
      - an explicit integer minor-unit value, e.g. price_cents: 1000
      - a human amount with unit=dollars, e.g. amount: "10.00"
      - a human amount with unit=cents, e.g. amount: 1000
    Dollar values are converted with Decimal (never binary float).
    """
    if cents_key in data and data[cents_key] is not None:
        raw = Decimal(str(data[cents_key]))
        if raw != raw.to_integral_value():
            raise ValueError(f"{cents_key} must be a whole number")
        return int(raw)

    if amount_key not in data or data[amount_key] is None:
        return int(default_cents)

    try:
        raw = Decimal(str(data[amount_key]).replace(",", "").replace("$", "").strip())
    except (InvalidOperation, AttributeError):
        raise ValueError("Invalid monetary amount")

    unit = str(data.get(unit_key, "dollars")).lower()
    if unit in ("dollar", "dollars", "usd", "$"):
        cents = raw * 100
        if cents != cents.to_integral_value():
            raise ValueError("Dollar amounts may have no more than 2 decimal places")
        return int(cents)
    if unit in ("cent", "cents", "¢"):
        if raw != raw.to_integral_value():
            raise ValueError("Cent amounts must be whole numbers")
        return int(raw)
    raise ValueError("Unit must be 'dollars' or 'cents'")

def money_fields(prefix, cents):
    return {
        f"{prefix}_cents": int(cents),
        prefix: money(cents),
        f"{prefix}_dollars": f"{Decimal(int(cents)) / Decimal(100):.2f}",
    }

def product(pid):
    with db() as c:
        return c.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()

@app.route("/")
def index():
    with db() as c:
        products = c.execute("SELECT * FROM products ORDER BY id").fetchall()
        orders = c.execute("SELECT * FROM orders WHERE user_id=? ORDER BY created_at DESC LIMIT 8", (current_user(),)).fetchall()
    return render_template("index.html", products=products, orders=orders, mode=mode(), money=money)

@app.post("/login")
def login():
    username = request.form.get("username","alice")
    with db() as c:
        row = c.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
    if not row:
        flash("Use alice or bob; lab password is labpass.")
    else:
        session["user_id"] = row["id"]
        session["username"] = row["username"]
    return redirect(url_for("index"))

@app.post("/mode")
def set_mode():
    session["mode"] = "secure" if request.form.get("mode") == "secure" else "vulnerable"
    flash("Mode changed. Vulnerable mode is intentionally unsafe; secure mode applies server-side controls.")
    return redirect(url_for("index"))

@app.get("/api/products")
def products_api():
    with db() as c:
        rows = c.execute("SELECT id,name,price_cents,stock,max_per_user FROM products").fetchall()
    return jsonify([dict(r) for r in rows])

@app.post("/api/cart/update")
def cart_update():
    data = request.get_json(force=True)
    p = product(int(data.get("product_id", 101)))
    if not p: return jsonify(error="Unknown product"), 404
    try:
        qty = int(data.get("quantity", 1))
    except Exception:
        return jsonify(error="Quantity must be an integer"), 400
    if mode() == "secure":
        if qty < 1 or qty > p["stock"]:
            return jsonify(error="Quantity out of allowed range"), 400
        price = p["price_cents"]
    else:
        # Deliberately vulnerable: trusts caller-supplied price and accepts negative quantity.
        try:
            price = parse_money(
                data, "unit_price", "unit_price_cents", "price_unit",
                p["price_cents"]
            )
        except (InvalidOperation, ValueError) as exc:
            return jsonify(error=str(exc)), 400
    total = price * qty
    return jsonify(
        product_id=p["id"], quantity=qty,
        **money_fields("unit_price", price),
        **money_fields("total", total),
        mode=mode()
    )

@app.post("/api/coupons/apply")
def coupon_apply():
    data = request.get_json(force=True)
    code = str(data.get("coupon","")).upper()
    with db() as c:
        cp = c.execute("SELECT * FROM coupons WHERE code=?", (code,)).fetchone()
        if not cp: return jsonify(error="Invalid coupon"), 404
        if mode() == "secure":
            used = c.execute("SELECT 1 FROM coupon_redemptions WHERE coupon=? AND user_id=?", (code,current_user())).fetchone()
            if used or cp["uses"] >= cp["max_uses"]:
                return jsonify(error="Coupon already used or exhausted"), 409
        try:
            subtotal = parse_money(data, "subtotal", "subtotal_cents", "subtotal_unit", 50000)
        except (InvalidOperation, ValueError) as exc:
            return jsonify(error=str(exc)), 400
        discount = subtotal * cp["percent"] // 100
        total = subtotal - discount
        return jsonify(
            coupon=code, percent=cp["percent"],
            **money_fields("subtotal", subtotal),
            **money_fields("discount", discount),
            **money_fields("total", total),
            mode=mode(),
            note="Apply endpoint previews discount; order creation records redemption."
        )

@app.post("/api/checkout")
def checkout():
    data = request.get_json(force=True)
    try:
        pid = int(data.get("product_id", 101))
        qty = int(data.get("quantity", 1))
    except (TypeError, ValueError):
        return jsonify(error="Product ID and quantity must be integers"), 400
    coupon = str(data.get("coupon", "")).strip().upper() or None
    if coupon and len(coupon) > 64:
        return jsonify(error="Coupon code is too long"), 400

    secure_mode = mode() == "secure"
    with db() as c:
        # Serialize secure checkout validation and writes. This prevents two
        # concurrent requests from both passing cumulative limits or coupon checks.
        if secure_mode:
            c.execute("BEGIN IMMEDIATE")

        p = c.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
        if not p:
            return jsonify(error="Unknown product"), 404
        cp = c.execute("SELECT * FROM coupons WHERE code=?", (coupon,)).fetchone() if coupon else None
        if coupon and not cp:
            return jsonify(error="Invalid coupon"), 400

        if secure_mode:
            if qty < 1 or qty > p["stock"]:
                return jsonify(error="Invalid quantity"), 400
            prior = c.execute(
                "SELECT COALESCE(SUM(quantity),0) n FROM orders WHERE user_id=? AND product_id=? AND status!='cancelled'",
                (current_user(), pid)
            ).fetchone()["n"]
            if prior + qty > p["max_per_user"]:
                return jsonify(error="Per-customer purchase limit exceeded"), 409
            if coupon:
                used = c.execute(
                    "SELECT 1 FROM coupon_redemptions WHERE coupon=? AND user_id=?",
                    (coupon, current_user())
                ).fetchone()
                if cp["uses"] >= cp["max_uses"] or used:
                    return jsonify(error="Coupon already used or exhausted"), 409
            subtotal = p["price_cents"] * qty
            discount = subtotal * cp["percent"] // 100 if cp else 0
            total = subtotal - discount
        else:
            # Deliberately vulnerable: negative quantities and repeat coupon use are allowed.
            subtotal = p["price_cents"] * qty
            discount = subtotal * cp["percent"] // 100 if cp else 0
            total = subtotal - discount

        oid = uuid.uuid4().hex[:12]
        c.execute(
            "INSERT INTO orders(id,user_id,product_id,quantity,subtotal_cents,discount_cents,total_cents,coupon,status,payment_status) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (oid, current_user(), pid, qty, subtotal, discount, total, coupon, "created", "unpaid")
        )
        if coupon and secure_mode:
            c.execute(
                "INSERT INTO coupon_redemptions(coupon,user_id,order_id) VALUES(?,?,?)",
                (coupon, current_user(), oid)
            )
            updated = c.execute(
                "UPDATE coupons SET uses=uses+1 WHERE code=? AND uses < max_uses",
                (coupon,)
            )
            if updated.rowcount != 1:
                c.rollback()
                return jsonify(error="Coupon already used or exhausted"), 409
        c.commit()

    return jsonify(
        order_id=oid,
        **money_fields("subtotal", subtotal),
        **money_fields("discount", discount),
        **money_fields("total", total),
        status="created", payment_status="unpaid", mode=mode()
    ), 201

@app.post("/api/order/confirm")
def confirm():
    data = request.get_json(force=True)
    oid = str(data.get("order_id",""))
    with db() as c:
        order = c.execute("SELECT * FROM orders WHERE id=? AND user_id=?",(oid,current_user())).fetchone()
        if not order: return jsonify(error="Order not found"),404
        if mode()=="secure" and order["payment_status"]!="paid":
            return jsonify(error="Payment not completed"),409
        c.execute("UPDATE orders SET status='confirmed' WHERE id=?",(oid,))
        c.commit()
    return jsonify(order_id=oid,status="confirmed",payment_status=order["payment_status"],
                   note="Payment is simulated; no real payment is processed.",mode=mode())

@app.post("/api/payment/simulate")
def payment_simulate():
    data=request.get_json(force=True); oid=str(data.get("order_id",""))
    with db() as c:
        order=c.execute("SELECT * FROM orders WHERE id=? AND user_id=?",(oid,current_user())).fetchone()
        if not order:return jsonify(error="Order not found"),404
        c.execute("UPDATE orders SET payment_status='paid' WHERE id=?",(oid,))
        c.commit()
    return jsonify(order_id=oid,payment_status="paid",note="Simulation only. No payment gateway is connected.")

@app.post("/api/voucher/redeem")
def voucher_redeem():
    data=request.get_json(force=True); code=str(data.get("voucher","")); oid=str(data.get("order_id","manual-"+uuid.uuid4().hex[:6]))
    try:
        amount = parse_money(data, "amount", "amount_cents", "amount_unit", 50000)
    except (InvalidOperation, ValueError) as exc:
        return jsonify(error=str(exc)), 400
    if amount <= 0:
        return jsonify(error="Amount must be greater than zero"), 400
    if mode()=="secure":
        # Serialize this lab's redemption and make balance check + debit atomic.
        with LOCK, db() as c:
            c.execute("BEGIN IMMEDIATE")
            v=c.execute("SELECT * FROM vouchers WHERE code=?",(code,)).fetchone()
            if not v:return jsonify(error="Unknown voucher"),404
            if v["redeemed"] or v["balance_cents"] < amount:
                return jsonify(error="Voucher already redeemed or insufficient balance"),409
            c.execute("UPDATE vouchers SET balance_cents=balance_cents-?, redeemed=1 WHERE code=? AND redeemed=0 AND balance_cents>=?",(amount,code,amount))
            if c.total_changes < 1:return jsonify(error="Voucher unavailable"),409
            c.execute("INSERT INTO voucher_uses(code,order_id,amount_cents) VALUES(?,?,?)",(code,oid,amount))
            c.commit()
            remaining = v["balance_cents"] - amount
            return jsonify(status="redeemed", **money_fields("amount", amount),
                           **money_fields("remaining", remaining), mode=mode())
    # Deliberately vulnerable check-then-act sequence; the delay makes local race testing observable.
    with db() as c:
        v=c.execute("SELECT * FROM vouchers WHERE code=?",(code,)).fetchone()
    if not v:return jsonify(error="Unknown voucher"),404
    if v["balance_cents"] < amount:return jsonify(error="Insufficient balance"),409
    time.sleep(0.25)
    with db() as c:
        c.execute("UPDATE vouchers SET balance_cents=balance_cents-? WHERE code=?",(amount,code))
        c.execute("INSERT INTO voucher_uses(code,order_id,amount_cents) VALUES(?,?,?)",(code,oid,amount))
        c.commit()
    return jsonify(status="redeemed", **money_fields("amount", amount), mode=mode(),
                   warning="Intentional race-condition exercise.")

@app.post("/api/reset")
def reset():
    with db() as c:
        c.execute("DELETE FROM orders"); c.execute("DELETE FROM coupon_redemptions"); c.execute("DELETE FROM voucher_uses")
        c.execute("UPDATE coupons SET uses=0"); c.execute("UPDATE vouchers SET balance_cents=50000,redeemed=0")
        c.commit()
    return jsonify(status="reset",message="Lab data reset. Users and products retained.")

@app.post("/api/environments/start")
def start_lab_environment():
    data = request.get_json(silent=True) or {}
    challenge_id = str(data.get("challenge_id", ""))
    if challenge_id != "web-starter":
        return jsonify(error="Unknown challenge environment"), 400
    result, status = manager_request("/v1/environments/start", "POST", {
        "user_id": str(current_user()), "challenge_id": challenge_id
    })
    return jsonify(result), status

@app.post("/api/environments/access")
def access_lab_environment():
    # Short-lived signed capability for the localhost gateway.
    secret = os.environ.get("SHOPLAB_GATEWAY_SECRET", "")
    if len(secret) < 32:
        return jsonify(error="Configure SHOPLAB_GATEWAY_SECRET with at least 32 characters"), 503
    result, status = manager_request("/v1/environments/" + str(current_user()))
    if status != 200:
        return jsonify(result), status
    env = next((item for item in result.get("environments", []) if item.get("challenge_id") == "web-starter" and item.get("status") == "running"), None)
    if not env:
        return jsonify(error="Launch the HTTP Starter Target first"), 409
    claims = {"uid": str(current_user()), "cid": "web-starter", "exp": int(time.time()) + 600}
    payload = base64.urlsafe_b64encode(json.dumps(claims, separators=(",", ":")).encode()).decode().rstrip("=")
    signature = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
    url = os.environ.get("SHOPLAB_GATEWAY_URL", "http://127.0.0.1:5001")
    return jsonify(url=url + "/lab/" + payload + "." + signature + "/"), 200

@app.get("/api/environments")
def get_lab_environments():
    result, status = manager_request("/v1/environments/" + str(current_user()))
    return jsonify(result), status

@app.post("/api/environments/stop")
def stop_lab_environment():
    data = request.get_json(silent=True) or {}
    challenge_id = str(data.get("challenge_id", ""))
    if challenge_id != "web-starter":
        return jsonify(error="Unknown challenge environment"), 400
    result, status = manager_request(
        "/v1/environments/" + str(current_user()) + "/" + challenge_id, "DELETE"
    )
    return jsonify(result), status

@app.get("/api/ctf/challenges")
def ctf_challenges():
    with db() as c:
        rows = c.execute("SELECT ch.id,ch.title,ch.category,ch.difficulty,ch.points,ch.description, CASE WHEN s.id IS NULL THEN 0 ELSE 1 END solved FROM ctf_challenges ch LEFT JOIN ctf_solves s ON s.challenge_id=ch.id AND s.user_id=? ORDER BY ch.points", (current_user(),)).fetchall()
        score = c.execute("SELECT COALESCE(SUM(ch.points),0) FROM ctf_solves s JOIN ctf_challenges ch ON ch.id=s.challenge_id WHERE s.user_id=?", (current_user(),)).fetchone()[0]
    return jsonify(challenges=[dict(r) for r in rows], score=score)

@app.post("/api/ctf/submit")
def ctf_submit():
    data = request.get_json(force=True)
    challenge_id = str(data.get("challenge_id", ""))
    submitted = str(data.get("flag", "")).strip()
    with db() as c:
        challenge = c.execute("SELECT id,flag_hash,points FROM ctf_challenges WHERE id=?", (challenge_id,)).fetchone()
        if not challenge:
            return jsonify(error="Unknown challenge"), 404
        digest = hashlib.sha256(submitted.encode()).hexdigest()
        if not submitted or digest != challenge["flag_hash"]:
            return jsonify(correct=False, message="Incorrect flag. Review the hint and try again."), 400
        c.execute("INSERT OR IGNORE INTO ctf_solves(user_id,challenge_id) VALUES(?,?)", (current_user(), challenge_id))
        c.commit()
        score = c.execute("SELECT COALESCE(SUM(ch.points),0) FROM ctf_solves s JOIN ctf_challenges ch ON ch.id=s.challenge_id WHERE s.user_id=?", (current_user(),)).fetchone()[0]
    return jsonify(correct=True, message="Flag accepted!", points=challenge["points"], score=score)

@app.get("/api/ctf/hint/<challenge_id>")
def ctf_hint(challenge_id):
    with db() as c:
        row = c.execute("SELECT hint FROM ctf_challenges WHERE id=?", (challenge_id,)).fetchone()
    if not row: return jsonify(error="Unknown challenge"), 404
    return jsonify(hint=row["hint"])

@app.after_request
def add_training_clue_header(response):
    # Account-specific HTML, progress and capabilities must not be cached across switches.
    if request.path == "/" or request.path.startswith("/api/environments") or request.path == "/api/ctf/challenges":
        response.headers["Cache-Control"] = "no-store"
    # Deliberate clue for the local CTF header-inspection challenge only.
    if request.path == "/":
        response.headers["X-ShopLab-Hint"] = "SHOPLAB{headers_are_clues}"
    elif request.path == "/api/products":
        response.headers["X-ShopLab-Hint"] = "SHOPLAB{check_object_ownership}"
    return response

@app.get("/health")
def health(): return jsonify(status="ok",app="ShopLab",mode=mode())

init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
